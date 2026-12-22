#!/usr/bin/env python3
"""Write the replay fixtures: 200 ordinary baseline prices, then 200 more under a known price change.

The fixtures hold raw prices only. The gate has to work out the score itself.

Usage: python -m scripts.make_replay_cases
"""

import json
from pathlib import Path

import pandas as pd

BASELINE = Path("data/raw/online_retail_II.csv")
OUT = Path("replay-cases")
START = 20_000  # outside the first 10,000 rows, which the thresholds are calibrated on
WINDOW = 200
CASES = {"benign": 1.0, "adversarial": 1.3, "flash_crash": 0.4}  # multiplier on the second half


def main() -> None:
    df = pd.read_csv(BASELINE).iloc[START : START + 2 * WINDOW]
    for name, factor in CASES.items():
        with open(OUT / f"{name}.jsonl", "w", encoding="utf-8", newline="\n") as fh:
            for i, row in enumerate(df.itertuples()):
                price = row.Price * (factor if i >= WINDOW else 1.0)
                event = {"timestamp": row.InvoiceDate, "sku": row.StockCode, "price": round(price, 2)}
                fh.write(json.dumps(event, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
