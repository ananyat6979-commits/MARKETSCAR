# src/gate/gate_controller.py
"""
GateController - canonical enforcement wrapper.

Returns decision dict:
{
  "action": "OPEN"|"THROTTLE"|"HARD_LOCK",
  "diagnostics": {...},
  "receipt": {"payload": {...}, "signature": "<hex>"}
}
"""

import math
import time
from typing import Any, Dict, Optional, Tuple

from src.infra.crypto_signer import CryptoSigner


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
    ):
        self.signer = signer or CryptoSigner()
        self.thresholds = dict(thresholds or {})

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
        Returns: {"action":..., "diagnostics":..., "receipt": {"payload":..., "signature": "<hex>"}}
        """
        score = context.get("jsd_global")
        action, reason = self._decide(score)
        diagnostics = {"jsd_global": _unit(score), "reason": reason}

        receipt_payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "action_type": action_type,
            "payload": payload,
            "action": action,
            "diagnostics": diagnostics,
        }

        # Sign receipt payload (CryptoSigner accepts dict and will canonicalize)
        sig = self.signer.sign(receipt_payload)
        receipt = {"payload": receipt_payload, "signature": sig}

        return {
            "action": action,
            "diagnostics": diagnostics,
            "receipt": receipt,
        }
