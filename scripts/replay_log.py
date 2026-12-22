#!/usr/bin/env python3
# scripts/replay_log.py

# ensure repo root is on sys.path so `import src.*` works in CI/script-runner
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

"""
Replay a JSONL file of raw prices through the live gate and check what it decides.
The gate scores each window of prices against the frozen baseline. Fixtures carry no scores.

Every case starts with ordinary prices, so its first full window must be OPEN. The last window
must give the expected action.

Usage (CI), after scripts/calibrate.py:
python scripts/replay_log.py --case replay-cases/benign.jsonl --expect-action OPEN
"""
import argparse
import json
import os
import tempfile
from collections import Counter
from pathlib import Path

from src.gate.live_gate import LiveGate
from src.infra.crypto_signer import CryptoSigner
from src.infra.keys import write_ephemeral_rsa_keypair


def get_runtime_signer(priv_arg=None, pub_arg=None):
    # 1) explicit paths
    if priv_arg and pub_arg:
        return CryptoSigner(private_key_path=priv_arg, public_key_path=pub_arg)

    # 2) env paths
    priv_env = os.getenv("DEV_PRIVATE_KEY_PATH")
    pub_env = os.getenv("DEV_PUBLIC_KEY_PATH")
    if priv_env and pub_env:
        return CryptoSigner(private_key_path=priv_env, public_key_path=pub_env)

    # 3) generate ephemeral keys in tmpdir
    tmp = tempfile.mkdtemp(prefix="marketscar-keys-")
    priv = os.path.join(tmp, "dev_rsa.pem")
    pub = os.path.join(tmp, "dev_rsa.pub")
    write_ephemeral_rsa_keypair(priv, pub)
    return CryptoSigner(private_key_path=priv, public_key_path=pub)


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--case", required=True, help="Path to canonical replay jsonl"
    )
    p.add_argument(
        "--expect-action",
        required=True,
        help="Expected action (OPEN/THROTTLE/HARD_LOCK)",
    )
    p.add_argument("--baseline", default="data/raw/online_retail_II.csv")
    p.add_argument("--thresholds", default="config/frozen_thresholds.json")
    p.add_argument("--step", type=int, default=20, help="Judge a window every N events")
    p.add_argument("--priv", help="Path to private key (optional)")
    p.add_argument("--pub", help="Path to public key (optional)")
    return p.parse_args()


def load_case(path):
    events = []
    with open(path, encoding="utf-8") as fh:
        for line_number, line in enumerate(fh, start=1):
            event = json.loads(line)
            if type(event.get("price")) not in (float, int):
                raise ValueError(f"{path}:{line_number} requires a numeric price")
            events.append(event)
    return events


def main():
    args = parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        print("Case not found:", case_path)
        raise SystemExit(2)

    try:
        events = load_case(case_path)
    except (ValueError, OSError) as exc:
        print(f"Invalid replay fixture: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    # small deterministic signer (uses CLI args, env keys, or ephemeral keys)
    signer = get_runtime_signer(priv_arg=args.priv, pub_arg=args.pub)
    gate = LiveGate.from_frozen(args.baseline, args.thresholds, signer)
    prices = [ev["price"] for ev in events]
    if len(prices) < 2 * gate.window_size:
        print(f"Case needs at least {2 * gate.window_size} events, got {len(prices)}")
        raise SystemExit(2)

    decisions = []
    for end in range(gate.window_size, len(prices) + 1, args.step):
        last = events[end - 1]
        payload = {"sku": last.get("sku"), "price": last["price"]}
        decisions.append(gate.execute_pricing_action("publish_price", payload, prices[end - gate.window_size : end]))

    actions = [d["action"] for d in decisions]
    if actions[0] != "OPEN":
        print(f"FAIL: ordinary prices at the start gave {actions[0]}")
        raise SystemExit(3)
    if actions[-1] != args.expect_action:
        print(f"FAIL: expected {args.expect_action} but got {actions[-1]}")
        raise SystemExit(3)

    print(f"OK: {case_path} ended in {args.expect_action}, windows judged: {dict(Counter(actions))}")


if __name__ == "__main__":
    main()
