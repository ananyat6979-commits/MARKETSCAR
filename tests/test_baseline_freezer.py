import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "raw" / "online_retail_II.csv"


def freeze(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "baseline_freezer.py"), *args], capture_output=True, text=True)


def test_the_given_file_is_the_one_that_is_frozen(tmp_path):
    mine = tmp_path / "mine.csv"
    mine.write_text("".join(SAMPLE.read_text().splitlines(keepends=True)[:500]))
    out = tmp_path / "manifest.json"
    committed = (ROOT / "data" / "baselines" / "manifest.json").read_bytes()
    r = freeze("--input", str(mine), "--out", str(out), "--source-url", "https://example.org/data", "--note", "test import")
    assert r.returncode == 0, r.stderr
    manifest = json.loads(out.read_text())
    assert manifest["file"]["name"] == "mine.csv"
    assert manifest["statistics"]["num_records"] == 499
    assert manifest["source"] == {"url": "https://example.org/data", "type": "real", "note": "test import"}
    assert (ROOT / "data" / "baselines" / "manifest.json").read_bytes() == committed


def test_an_unknown_argument_is_an_error():
    r = freeze("--inptu", "x.csv")
    assert r.returncode == 2 and "unrecognized arguments" in r.stderr
