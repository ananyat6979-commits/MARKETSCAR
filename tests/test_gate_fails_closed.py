import pytest

from src.gate.gate_controller import GateController
from src.infra.crypto_signer import CryptoSigner
from src.infra.keys import write_ephemeral_rsa_keypair

GOOD = {"jsd_throttle": 0.1, "jsd_lock": 0.3}


@pytest.fixture(scope="module")
def signer(tmp_path_factory):
    d = tmp_path_factory.mktemp("keys")
    return CryptoSigner(*write_ephemeral_rsa_keypair(d / "k.pem", d / "k.pub"))


@pytest.mark.parametrize(
    "context",
    [
        {},
        {"jsd": 0.01},
        {"jsd_global": None},
        {"jsd_global": float("nan")},
        {"jsd_global": float("inf")},
        {"jsd_global": -0.1},
        {"jsd_global": 1.1},
        {"jsd_global": "0.01"},
        {"jsd_global": False},
    ],
)
def test_a_score_the_gate_cannot_judge_locks(signer, context):
    decision = GateController(signer, GOOD).execute_pricing_action("publish_price", {}, context)
    assert decision["action"] == "HARD_LOCK"
    assert decision["diagnostics"]["reason"] in ("missing_score", "invalid_score")


@pytest.mark.parametrize(
    "thresholds",
    [
        None,
        {"jsd_lock": 0.3},
        {"jsd_throttle": 0.1},
        {"typo": 0.1},
        {"jsd_throttle": 0.3, "jsd_lock": 0.1},
        {"jsd_throttle": float("nan"), "jsd_lock": 0.3},
        {"jsd_throttle": 0.1, "jsd_lock": 1e9},
    ],
)
def test_thresholds_the_gate_cannot_trust_lock(signer, thresholds):
    decision = GateController(signer, thresholds).execute_pricing_action("publish_price", {}, {"jsd_global": 0.0})
    assert decision["action"] == "HARD_LOCK"
    assert decision["diagnostics"]["reason"] == "invalid_thresholds"


@pytest.mark.parametrize(
    ("score", "action"),
    [(0, "OPEN"), (0.0999, "OPEN"), (0.1, "THROTTLE"), (0.2999, "THROTTLE"), (0.3, "HARD_LOCK"), (1, "HARD_LOCK")],
)
def test_boundaries(signer, score, action):
    decision = GateController(signer, GOOD).execute_pricing_action("publish_price", {}, {"jsd_global": score})
    assert decision["action"] == action
