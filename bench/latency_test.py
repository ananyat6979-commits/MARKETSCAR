"""Time one live decision: score a window of 200 prices, decide, sign and store the receipt.

Usage, after scripts/calibrate.py: python -m bench.latency_test
"""

import statistics
import tempfile
import time

import pandas as pd

from src.audit.audit_logger import AuditLogger
from src.gate.live_gate import LiveGate
from src.infra.crypto_signer import CryptoSigner
from src.infra.keys import write_ephemeral_rsa_keypair

BASELINE = "data/raw/online_retail_II.csv"


def main(iterations: int = 200) -> None:
    with tempfile.TemporaryDirectory() as d:
        signer = CryptoSigner(*write_ephemeral_rsa_keypair(f"{d}/k.pem", f"{d}/k.pub"))
        gate = LiveGate.from_frozen(BASELINE, "config/frozen_thresholds.json", signer, AuditLogger(f"{d}/decisions.log"))
        window = pd.read_csv(BASELINE)["Price"].to_numpy()[-gate.window_size :]
        times = []
        for _ in range(iterations):
            start = time.perf_counter()
            gate.execute_pricing_action("publish_price", {"sku": "SKU-1", "price": 1.0}, window)
            times.append((time.perf_counter() - start) * 1000)
    q = statistics.quantiles(times, n=100)
    print(f"{iterations} decisions, one at a time: p50={q[49]:.2f} ms p95={q[94]:.2f} ms p99={q[98]:.2f} ms")


if __name__ == "__main__":
    main()
