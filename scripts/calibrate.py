#!/usr/bin/env python3
# scripts/calibrate.py
"""
Deterministic calibrate script used in CI.

Usage:
python scripts/calibrate.py --input data/raw/online_retail_II.csv --rows 1000 --seed 42 --out config/frozen_thresholds.json
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.diagnostic.jsd_calculator import compute_jsd_distribution

THROTTLE_PERCENTILE = 99  # about 1 ordinary window in 100 is throttled
LOCK_SHIFTS = (0.6, 1 / 0.6)  # a fall to 60% of usual prices, or the matching rise, must lock
LOCK_PERCENTILE = 1  # in 99 of 100 windows
REPORT_SHIFTS = (0.1, 0.4, 0.6, 0.8, 0.9, 1.1, 1.25, 1.5, 2.0, 10.0)


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="Path to CSV baseline")
    p.add_argument(
        "--rows",
        type=int,
        default=10000,
        help="Rows to sample from top for calibration",
    )
    p.add_argument(
        "--seed", type=int, default=42, help="Deterministic RNG seed"
    )
    p.add_argument(
        "--out",
        required=True,
        help="Output JSON path (config/frozen_thresholds.json)",
    )
    p.add_argument(
        "--n-bins",
        type=int,
        default=128,
        help="Bins used by histogram fallback / grid size",
    )
    p.add_argument(
        "--bw",
        type=float,
        default=None,
        help="bandwidth for gaussian_kde if available",
    )
    p.add_argument(
        "--n-bootstrap", type=int, default=200, help="Bootstrap iterations"
    )
    p.add_argument(
        "--window-size",
        type=int,
        default=200,
        help="Consecutive prices the live gate scores at a time",
    )
    p.add_argument(
        "--price-col",
        type=str,
        default=None,
        help="Price column name (auto-detected if not set)",
    )
    return p.parse_args()


def ensure_out_path(out_path: str):
    out_dir = os.path.dirname(out_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)


def _detect_price_column(df: pd.DataFrame, explicit: str | None) -> str:
    if explicit:
        if explicit in df.columns:
            return explicit
        raise KeyError(
            f"Requested price column '{explicit}' not present. Available: {list(df.columns)}"
        )
    # common candidates
    candidates = [
        "price",
        "Price",
        "unit_price",
        "UnitPrice",
        "Unit Price",
        "Unit price",
        "Unit_Price",
    ]
    for c in candidates:
        if c in df.columns:
            return c
    # fallback: try numeric columns that look like price
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    if len(numeric_cols) == 1:
        return numeric_cols[0]
    raise KeyError(
        f"Could not auto-detect price column. Candidates: {candidates}. Available columns: {list(df.columns)}"
    )


def main():
    args = parse_args()
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: input file not found: {input_path}")
        raise SystemExit(2)

    ensure_out_path(args.out)

    # Read CSV deterministically; keep InvoiceDate parse attempt but don't fail if absent
    df = pd.read_csv(input_path)
    if "InvoiceDate" in df.columns:
        df["InvoiceDate"] = pd.to_datetime(
            df["InvoiceDate"], errors="coerce", utc=True
        )

    if args.rows and len(df) > args.rows:
        df = df.head(args.rows)

    price_col = _detect_price_column(df, args.price_col)

    if len(df) < 10 * args.window_size:
        print(f"ERROR: {len(df)} rows is too few for windows of {args.window_size}; need at least 10 times as many")
        raise SystemExit(2)

    def window_scores(shift: float) -> np.ndarray:
        return np.array(
            compute_jsd_distribution(
                df,
                seed=args.seed,
                price_col=price_col,
                n_bootstrap=args.n_bootstrap,
                sample_size=args.window_size,
                n_bins=args.n_bins,
                bw=args.bw,
                contiguous=True,
                shift=shift,
            )
        )

    throttle = float(np.percentile(window_scores(1.0), THROTTLE_PERCENTILE))
    lock = float(min(np.percentile(window_scores(s), LOCK_PERCENTILE) for s in LOCK_SHIFTS))
    if throttle >= lock:
        print(f"ERROR: ordinary windows score up to {throttle:.6f} and a large price move only {lock:.6f}; use a larger --window-size")
        raise SystemExit(3)

    shift_report = {}
    for shift in REPORT_SHIFTS:
        scores = window_scores(shift)
        shift_report[f"{shift:g}"] = {
            "throttle_or_lock": round(float(np.mean(scores >= throttle)), 3),
            "lock": round(float(np.mean(scores >= lock)), 3),
        }

    out = {
        "seed": int(args.seed),
        "price_col": price_col,
        "rows": int(len(df)),
        "window_size": int(args.window_size),
        "n_bins": int(args.n_bins),
        "bw": args.bw,
        "baseline_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "thresholds": {"jsd_throttle": throttle, "jsd_lock": lock},
        "share_of_windows_flagged_by_price_shift": shift_report,
        "calibration_timestamp_utc": datetime.utcnow().isoformat() + "Z",
        "notes": "Windows of consecutive rows scored against the whole baseline. Shift results use the same data as the thresholds.",
    }

    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)

    print(f"WROTE: {args.out}")
    print(f"seed={args.seed} price_col={price_col} rows={len(df)} throttle={throttle:.6f} lock={lock:.6f}")


if __name__ == "__main__":
    main()
