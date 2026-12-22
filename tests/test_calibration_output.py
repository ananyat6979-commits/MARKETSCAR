import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.diagnostic.jsd_calculator import PriceBaseline
from src.gate.live_gate import LiveGate
from src.infra.crypto_signer import CryptoSigner
from src.infra.keys import write_ephemeral_rsa_keypair

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "data" / "raw" / "online_retail_II.csv"


def run(script, *args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *args], cwd=ROOT, capture_output=True, text=True)


@pytest.fixture(scope="module")
def frozen(tmp_path_factory):
    out = tmp_path_factory.mktemp("config") / "frozen_thresholds.json"
    r = run("calibrate.py", "--input", str(BASELINE), "--out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    return out


@pytest.fixture(scope="module")
def live(frozen, tmp_path_factory):
    d = tmp_path_factory.mktemp("keys")
    signer = CryptoSigner(*write_ephemeral_rsa_keypair(d / "k.pem", d / "k.pub"))
    return LiveGate.from_frozen(str(BASELINE), str(frozen), signer)


@pytest.fixture(scope="module")
def later_windows():
    """Prices the thresholds were not calibrated on."""
    prices = pd.read_csv(BASELINE)["Price"].to_numpy()[10_000:]
    return [prices[i : i + 200] for i in range(0, 20_000, 200)]


def actions(live, windows):
    return [live.execute_pricing_action("publish_price", {}, w)["action"] for w in windows]


def test_ordinary_prices_are_rarely_stopped(live, later_windows):
    got = actions(live, later_windows)
    assert got.count("OPEN") >= 95 and got.count("HARD_LOCK") == 0


def test_a_crash_never_returns_open_and_almost_always_locks(live, later_windows):
    got = actions(live, [w * 0.4 for w in later_windows])
    assert "OPEN" not in got and got.count("HARD_LOCK") >= 99


def test_prices_far_outside_the_baseline_score_near_one(live, later_windows):
    assert live.baseline.score(later_windows[0] * 1000) > 0.95


@pytest.mark.parametrize("bad", [[], [1.0] * 199, [1.0] * 199 + [float("nan")], [1.0] * 199 + [-1.0], [None] * 200])
def test_a_window_that_cannot_be_scored_locks(live, bad):
    assert live.execute_pricing_action("publish_price", {}, bad)["action"] == "HARD_LOCK"


def test_thresholds_only_load_with_their_own_baseline(frozen, tmp_path):
    other = tmp_path / "other.csv"
    other.write_text(BASELINE.read_text().replace("3.35", "3.36", 1))
    with pytest.raises(ValueError, match="not the baseline"):
        LiveGate.from_frozen(str(other), str(frozen))


def test_calibration_reports_what_it_can_and_cannot_catch(frozen):
    report = json.loads(frozen.read_text())["share_of_windows_flagged_by_price_shift"]
    assert report["0.4"]["lock"] >= 0.99
    assert report["0.9"]["throttle_or_lock"] < 0.5  # a 10% move is mostly invisible at this window size


def test_the_baseline_scores_zero_against_itself():
    prices = np.random.RandomState(0).lognormal(1, 0.5, 2000)
    assert PriceBaseline(prices).score(prices) == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize(("case", "action"), [("benign", "OPEN"), ("adversarial", "THROTTLE"), ("flash_crash", "HARD_LOCK")])
def test_replays_from_raw_prices(frozen, case, action):
    r = run("replay_log.py", "--case", f"replay-cases/{case}.jsonl", "--thresholds", str(frozen), "--expect-action", action)
    assert r.returncode == 0, r.stdout + r.stderr
