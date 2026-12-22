import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jsonschema
import pytest

from src.audit.audit_logger import AuditLogger, verify_chain
from src.gate.gate_controller import GateController
from src.infra.crypto_signer import CryptoSigner
from src.infra.keys import write_ephemeral_rsa_keypair

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "schemas" / "audit_receipt.schema.json").read_text())


@pytest.fixture
def signer(tmp_path):
    return CryptoSigner(*write_ephemeral_rsa_keypair(tmp_path / "k.pem", tmp_path / "k.pub"))


@pytest.fixture
def log(tmp_path):
    return AuditLogger(str(tmp_path / "audit" / "decisions.log"))


@pytest.fixture
def receipts(signer, log):
    gate = GateController(signer, {"jsd_throttle": 0.1, "jsd_lock": 0.3}, log)
    for score in (0.01, 0.2, 0.9, None):
        gate.execute_pricing_action("publish_price", {"sku": "Å", "price": 1.5}, {"jsd_global": score})
    return log.read_all()


def test_receipts_match_the_schema_and_verify(receipts, signer, log):
    for r in receipts:
        jsonschema.validate(r, SCHEMA)
    assert [r["action_taken"] for r in receipts] == ["OPEN", "THROTTLE", "HARD_LOCK", "HARD_LOCK"]
    assert verify_chain(receipts, signer, log.head) == []


def test_an_edited_receipt_is_detected(receipts, signer):
    edited = copy.deepcopy(receipts)
    edited[1]["action_taken"] = "OPEN"
    assert any("receipt 1" in p for p in verify_chain(edited, signer))


def test_a_deleted_or_reordered_receipt_is_detected(receipts, signer):
    assert verify_chain(receipts[:1] + receipts[2:], signer)
    assert verify_chain([receipts[1], receipts[0], *receipts[2:]], signer)


def test_a_cut_off_tail_needs_the_remembered_head(receipts, signer, log):
    assert verify_chain(receipts[:-1], signer) == []
    assert verify_chain(receipts[:-1], signer, log.head)


def test_the_chain_continues_after_a_restart_and_across_threads(receipts, signer, log):
    again = AuditLogger(log.log_path)
    gate = GateController(signer, {"jsd_throttle": 0.1, "jsd_lock": 0.3}, again)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: gate.execute_pricing_action("publish_price", {"i": i}, {"jsd_global": 0.0}), range(30)))
    assert len(again.read_all()) == 34
    assert verify_chain(again.read_all(), signer, again.head) == []


def test_no_decision_without_a_stored_receipt(signer, log, monkeypatch):
    def full_disk(_fd):
        raise OSError("no space left")

    monkeypatch.setattr(os, "fsync", full_disk)
    with pytest.raises(OSError):
        GateController(signer, {"jsd_throttle": 0.1, "jsd_lock": 0.3}, log).execute_pricing_action("p", {}, {"jsd_global": 0.0})
    assert log.read_all() == []


@pytest.mark.parametrize("bad", ["zz", "abc", "", "00", None, 7])
def test_verify_returns_false_on_a_malformed_signature(signer, bad):
    assert signer.verify(b"x", bad) is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_the_private_key_is_owner_only(signer):
    assert os.stat(signer.private_key_path).st_mode & 0o777 == 0o600
