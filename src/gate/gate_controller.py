# src/gate/gate_controller.py
"""
GateController - canonical enforcement wrapper.

Returns decision dict:
{
  "action": "OPEN"|"THROTTLE"|"HARD_LOCK",
  "diagnostics": {...},
  "receipt": {...}   # see schemas/audit_receipt.schema.json
}
"""

import hashlib
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from src.audit.audit_logger import GENESIS, AuditLogger, decision_hash
from src.infra.crypto_signer import CryptoSigner
from src.utils.canonical import canonical_bytes


def _unit(value: Any) -> Optional[float]:
    """The value as a float if it is a real number in [0, 1], otherwise None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and 0 <= value <= 1 else None


class GateController:
    """
    Fails closed: anything the gate cannot judge is a HARD_LOCK, with the reason in the receipt.
    Uses >= for threshold boundary checks (so threshold==0 forces lock).
    """

    def __init__(
        self,
        signer: Optional[CryptoSigner] = None,
        thresholds: Optional[Dict[str, float]] = None,
        log: Optional[AuditLogger] = None,
    ):
        self.signer = signer or CryptoSigner()
        self.thresholds = dict(thresholds or {})
        self.log = log
        self.policy_id = hashlib.sha256(canonical_bytes(self.thresholds)).hexdigest()

    def _decide(self, score: Any) -> Tuple[str, str]:
        """Return (action, reason). OPEN needs a valid score below two valid thresholds."""
        throttle = _unit(self.thresholds.get("jsd_throttle"))
        lock = _unit(self.thresholds.get("jsd_lock"))
        if throttle is None or lock is None or throttle > lock:
            return "HARD_LOCK", "invalid_thresholds"
        jsd = _unit(score)
        if jsd is None:
            return "HARD_LOCK", "missing_score" if score is None else "invalid_score"
        if jsd >= lock:
            return "HARD_LOCK", "at_or_above_lock"
        if jsd >= throttle:
            return "THROTTLE", "at_or_above_throttle"
        return "OPEN", "below_throttle"

    def execute_pricing_action(
        self,
        action_type: str,
        payload: Dict[str, Any],
        context: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Execute a governed action (entrypoint).
        context may contain diagnostic values (e.g., {"jsd_global": 0.92})
        Returns: {"action":..., "diagnostics":..., "receipt":...}

        With a log, the receipt is stored before the decision is returned. If it cannot be stored,
        this raises and the caller has no approval to act on.
        """
        score = context.get("jsd_global")
        action, reason = self._decide(score)
        diagnostics = {"jsd_global": _unit(score), "reason": reason}

        def build(previous_hash: str) -> Dict[str, Any]:
            receipt: Dict[str, Any] = {
                "id": str(uuid.uuid4()),
                "timestamp_iso": datetime.now(timezone.utc).isoformat(),
                "previous_hash": previous_hash,
                "diagnostic": diagnostics,
                "policy_snapshot_id": self.policy_id,
                "action_requested": action_type,
                "action_taken": action,
                "signer_public_key": self.signer.public_key_pem(),
                "metadata": {"payload": payload},
            }
            receipt["decision_hash"] = decision_hash(receipt)
            receipt["signature"] = self.signer.sign(receipt["decision_hash"].encode("ascii"))
            return receipt

        receipt = self.log.append(build) if self.log else build(GENESIS)

        return {
            "action": action,
            "diagnostics": diagnostics,
            "receipt": receipt,
        }
