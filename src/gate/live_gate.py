"""Score live prices against the frozen baseline and let the gate decide."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import pandas as pd

from src.audit.audit_logger import AuditLogger
from src.diagnostic.jsd_calculator import PriceBaseline, usable_prices
from src.gate.gate_controller import GateController
from src.infra.crypto_signer import CryptoSigner


class LiveGate:
    """Decides on a window of recent prices. The caller never supplies the score."""

    def __init__(self, baseline: PriceBaseline, gate: GateController, window_size: int):
        self.baseline = baseline
        self.gate = gate
        self.window_size = window_size

    @classmethod
    def from_frozen(
        cls,
        baseline_csv: str,
        thresholds_path: str,
        signer: Optional[CryptoSigner] = None,
        log: Optional[AuditLogger] = None,
    ) -> "LiveGate":
        """Load the thresholds and the exact baseline file they were calibrated on."""
        cfg = json.loads(Path(thresholds_path).read_text(encoding="utf-8"))
        raw = Path(baseline_csv).read_bytes()
        if hashlib.sha256(raw).hexdigest() != cfg["baseline_sha256"]:
            raise ValueError(f"{baseline_csv} is not the baseline these thresholds were calibrated on")
        prices = usable_prices(pd.read_csv(baseline_csv, nrows=cfg["rows"])[cfg["price_col"]])
        baseline = PriceBaseline(prices, n_bins=cfg["n_bins"], bw=cfg["bw"])
        return cls(baseline, GateController(signer, cfg["thresholds"], log), cfg["window_size"])

    def execute_pricing_action(self, action_type: str, payload: Dict[str, Any], recent_prices: Sequence[float]) -> Dict[str, Any]:
        """A window that is short, or holds a price that cannot be scored, has no score, so the gate locks."""
        score = None
        if len(recent_prices) == self.window_size:
            try:
                score = self.baseline.score(recent_prices)
            except (TypeError, ValueError):
                score = None
        return self.gate.execute_pricing_action(action_type, payload, {"jsd_global": score})
