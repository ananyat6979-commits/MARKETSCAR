# src/audit/audit_logger.py
import hashlib
import json
import os
import threading
from typing import Any, Callable, Dict, List

from src.utils.canonical import canonical_bytes

GENESIS = "0" * 64
Receipt = Dict[str, Any]


def decision_hash(receipt: Receipt) -> str:
    """Hash of everything in the receipt except the hash itself and the signature over it."""
    body = {k: v for k, v in receipt.items() if k not in ("decision_hash", "signature")}
    return hashlib.sha256(canonical_bytes(body)).hexdigest()


class AuditLogger:
    """
    Append-only log of canonical JSON lines. Each receipt names the hash of the one before it, so an
    edited, removed or reordered receipt breaks the chain.

    One process writes a log. Threads in that process are safe.
    """

    def __init__(self, log_path: str = "data/audit/decisions.log"):
        self.log_path = log_path
        os.makedirs(os.path.dirname(self.log_path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        receipts = self.read_all()
        self.head = receipts[-1]["decision_hash"] if receipts else GENESIS

    def append(self, build: Callable[[str], Receipt]) -> Receipt:
        """Build a receipt on top of the current head and store it. A failed write raises."""
        with self._lock:
            receipt = build(self.head)
            line = canonical_bytes(receipt) + b"\n"
            with open(self.log_path, "ab") as fh:
                start = fh.tell()
                try:
                    fh.write(line)
                    fh.flush()
                    os.fsync(fh.fileno())
                except OSError:
                    fh.truncate(start)  # a receipt nobody was given must not stay in the chain
                    raise
            self.head = receipt["decision_hash"]
            return receipt

    def read_all(self) -> List[Receipt]:
        """Every stored receipt. A line that cannot be read raises, because skipping it would hide damage."""
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]


def verify_chain(receipts: List[Receipt], signer, expected_head: str | None = None) -> List[str]:
    """Return the problems found, or an empty list.

    A chain cannot show that its newest receipts were cut off. Keep the last head somewhere else and
    pass it as expected_head to catch that."""
    problems = []
    previous = GENESIS
    for i, receipt in enumerate(receipts):
        if receipt.get("previous_hash") != previous:
            problems.append(f"receipt {i}: does not follow the receipt before it")
        actual = decision_hash(receipt)
        if receipt.get("decision_hash") != actual:
            problems.append(f"receipt {i}: contents do not match its hash")
        if not signer.verify(actual.encode("ascii"), receipt.get("signature", "")):
            problems.append(f"receipt {i}: signature is not valid")
        previous = receipt.get("decision_hash")
    if expected_head is not None and previous != expected_head:
        problems.append("the log does not end at the expected receipt")
    return problems
