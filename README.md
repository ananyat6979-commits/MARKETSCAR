# MARKETSCAR

> "MARKETSCAR doesn't predict prices. It tells you when your automation no longer understands the market it's operating in."

**A governance system for algorithmic pricing risk.**

---

## Project Status

- **Phase 1:** Synthetic data generation and baseline freezing.
- **Phase 2:** Jensen-Shannon divergence between live price windows and the frozen baseline.
- **Phase 3:** Thresholds calibrated on ordinary windows and on known price shifts.
- **Phase 4:** Policy gate that locks on anything it cannot judge.
- **Phase 5:** Signed, hash-chained audit receipts.
- ⏳ **Phase 6:** AI Narrator (Amazon Bedrock) - PENDING
- ⏳ **Phase 7:** UI/UX - PENDING
- ⏳ **Phase 8:** QA Matrix - PENDING
- ⏳ **Phase 9:** Demo & Pitch - PENDING

---

## What MARKETSCAR Is

A **circuit breaker for algorithmic pricing systems** that:

- Detects when market behavior diverges from statistical baselines
- Answers OPEN, THROTTLE or HARD_LOCK before a price is published. Your pricing code must obey the answer
- Generates cryptographically signed audit receipts
- Uses AI ONLY to explain decisions (never to make them)

---

## What MARKETSCAR Is NOT

❌ A price optimization system  
❌ A demand forecasting tool  
❌ A recommendation engine  
❌ An AI decision maker  
❌ A replacement for human judgment

---

## Problem Statement

**Algorithmic pricing systems fail catastrophically when:**

1. **Flash crashes:** Self-reinforcing feedback loops
2. **Adversarial spoofing:** Coordinated price manipulation
3. **Regime changes:** Market structure shifts (Black Friday, supply shocks)
4. **Bot wars:** Competing algorithms create unstable equilibria

**Impact:** Billions in losses, reputational damage, regulatory scrutiny.

---

## Solution Architecture

```
┌────────────────────────────────────────────────────────────┐
│                   PRICING AUTOMATION                       │
│            (Your existing pricing agent)                   │
└───────────────────────┬────────────────────────────────────┘
                        │
                        ▼
        ┌───────────────────────────────┐
        │    MARKETSCAR GOVERNANCE      │
        │                               │
        │  1. Statistical Diagnostics   │◄─── Frozen Baselines
        │     (Jensen-Shannon Div)      │
        │                               │
        │  2. Policy Gate               │◄─── Business Config
        │     OPEN / THROTTLE / LOCK    │
        │                               │
        │  3. Audit Logger              │
        │     (Cryptographic Receipts)  │
        │                               │
        │  4. AI Narrator (Bedrock)     │◄─── Explain Only
        │     (Human-readable output)   │
        └───────────────┬───────────────┘
                        │
                        ▼
        ┌───────────────────────────────┐
        │     PRICING API               │
        │  (if gate allows execution)   │
        └───────────────────────────────┘
```

---

## How the Gate Decides

1. `scripts/calibrate.py` scores windows of 200 consecutive baseline prices against the whole baseline.
   THROTTLE starts where only 1 ordinary window in 100 scores. HARD_LOCK starts where 99 in 100 windows
   score after prices fall to 60% of normal, or rise by the matching factor.
2. `LiveGate` scores the latest 200 prices with the same method. It refuses to load thresholds that were
   calibrated on a different baseline file.
3. A short window, a missing, negative or non-finite price, or an invalid threshold gives HARD_LOCK.
4. The receipt is signed, linked to the one before it and stored before the decision is returned.

What the calibration on the synthetic sample shows (first 10,000 rows, seed 42, same data as the thresholds):

| Every price multiplied by | THROTTLE or HARD_LOCK | HARD_LOCK |
|---------------------------|-----------------------|-----------|
| 0.4                       | 100%                  | 100%      |
| 0.6                       | 100%                  | 99%       |
| 0.8                       | 80%                   | 1%        |
| 0.9                       | 14%                   | 0%        |
| 1.1                       | 7%                    | 0%        |
| 1.25                      | 71%                   | 2%        |
| 1.5                       | 100%                  | 67%       |
| 2.0                       | 100%                  | 100%      |

**Limits.** The gate looks at the spread of all prices together. It mostly misses moves of 10%, and a change in
one product among many. A change in which products sell can look like a price change. These figures come from
synthetic data, so calibrate on your own before relying on them.

---

## Key Principles

### 1. DIAGNOSIS ≠ POLICY
- **Math** determines regime (JSD, distribution shift)
- **Business** determines action (OPEN/THROTTLE/LOCK)

### 2. FALSE APPROVALS ARE CATASTROPHIC
- System is conservative by design
- False abstentions (blocking safe actions) are acceptable
- False approvals (allowing risky actions) are not

### 3. DETERMINISM OVER CLEVERNESS
- Reproducible statistics (fixed RNG seeds)
- No black-box models
- Every decision is auditable

### 4. MONITORING ≠ INTERVENTION
- Detection alone is useless
- A decision without a stored receipt is never returned

### 5. NO SILENT FAILURES
- Every decision generates cryptographic receipt
- Tampering is detectable

---

## Quick Start

### Prerequisites

```bash
python >= 3.10
pip
git
```

### Installation

```bash
# Clone repository
git clone https://github.com/ananyat6979-commits/MARKETSCAR.git
cd MARKETSCAR

# Install dependencies
pip install -r requirements.txt

# Generate synthetic baseline data
python3 scripts/generate_synthetic_data.py

# Freeze baseline with SHA256 hash
python3 scripts/baseline_freezer.py

# Calibrate the thresholds
python3 scripts/calibrate.py --input data/raw/online_retail_II.csv --out config/frozen_thresholds.json

# Replay a 60% price crash through the gate
python3 scripts/replay_log.py --case replay-cases/flash_crash.jsonl --expect-action HARD_LOCK

# Run the tests
python3 -m pytest -q
```

---

## Repository Structure

```
marketscar/
├── data/
│   ├── raw/                    # Baseline datasets
│   │   ├── online_retail_II.csv
│   │   └── metadata.json
│   └── baselines/              # Frozen manifests
│       └── manifest.json       # SHA256 hashes
│
├── src/
│   ├── data/                   # Data layer
│   │   └── replay.py          # Event streamer
│   ├── diagnostic/            # Drift score (Phase 2)
│   ├── gate/                  # Policy enforcement (Phase 4)
│   ├── audit/                 # Receipt chain (Phase 5)
│   └── infra/                 # Signing keys
│
├── scripts/
│   ├── generate_synthetic_data.py
│   ├── baseline_freezer.py
│   └── calibrate.py           # Threshold tuning (Phase 3)
│
├── tests/
│   └── test_*.py
│
├── config/
│   └── frozen_thresholds.json # Written by calibrate.py, not committed
│
├── docs/
│   └── PHASE1_README.md       # Detailed docs
│
├── requirements.txt
└── README.md
```

---

## Data and Replay (Phase 1)

### Data Provenance ✅
- Deterministic synthetic data generation (UCI-compatible)
- SHA256 cryptographic baseline freezing
- Tamper-evident manifest generation

### Replay Engine ✅
- Stream historical data as live events
- Hash verification on load
- Configurable playback speed (1x - 100x)
- Time-window extraction (14-day baselines)
- Adversarial scenario injection

### Tests
- Run in CI on every push, with a calibration and three replays from raw prices

---

## Production Deployment Note

**CRITICAL:** This repository uses **synthetic data** for development/demo.

Production deployments MUST use real UCI Online Retail II dataset:
```
https://archive.ics.uci.edu/ml/machine-learning-databases/00502/online_retail_II.xlsx
```

Replace synthetic data by:
1. Download UCI dataset in environment with network access
2. Convert to CSV: `data/raw/online_retail_II.csv`
3. Freeze and calibrate it: `scripts/upgrade_to_production.sh data/raw/online_retail_II.csv`
4. Update manifest hash in deployment pipeline

---

## Technical Guarantees

| Property           | Guarantee                                    |
|--------------------|----------------------------------------------|
| Determinism        | Same input → same output (bit-for-bit)       |
| Tamper Detection   | Edited, removed or reordered receipts break the chain. A cut-off tail needs the last hash kept elsewhere |
| Auditability       | With an `AuditLogger`, every decision is signed and stored |
| Reproducibility    | Third parties can verify baselines           |
| Conservative       | False abstentions > false approvals          |

---

---

## Acknowledgments

- UCI Machine Learning Repository (Online Retail II dataset)
- Amazon Bedrock (AI narration, Phase 6)
- Constitution-driven execution methodology

# GUIDANCE
# CI SECRET USAGE (exact)
# - Do NOT store private keys in the repository.
# - For GitHub Actions use repository Secrets and pass them as file contents or environment variables.
#   Example: add a secret named DEV_PRIVATE_KEY_PEM (PEM file content) and write it to /tmp/dev_rsa.pem at job start:
#     - name: Restore private key
#       run: echo "$DEV_PRIVATE_KEY_PEM" > /tmp/dev_rsa.pem && chmod 600 /tmp/dev_rsa.pem
#       env:
#         DEV_PRIVATE_KEY_PEM: ${{ secrets.DEV_PRIVATE_KEY_PEM }}
#     - name: Set DEV_PRIVATE_KEY_PATH
#       run: echo "DEV_PRIVATE_KEY_PATH=/tmp/dev_rsa.pem" >> $GITHUB_ENV
# - For local dev use src/infra/keys.generate_rsa_keypair(...) to produce ephemeral keys.

## License

Apache-2.0, see [LICENSE](LICENSE).
