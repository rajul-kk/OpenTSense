# F53: Power-Correlated Dynamic Droop on the Ring-Oscillator Sensor Supply (RQ3) — **PASS**

- **Date:** 30 Nov 2026
- **Verdict:** **PASS**. Every validity check holds (`result.json` `checks`): G84's case set, chips 31-40, salt
  153, every arm present, 10,000 resamples, every number finite, provenance, exact G106 parity, and the can-fail
  arm fails.
- **Registration:** [registration.md](registration.md) (queued `#485` before the single run; queue numbers and times here come from the commit queue's metadata and the run directory's timestamps). `run.py` sha256
  `8e8d673b…`.
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `1ae44159…`),
  [record/gated/scores.json](record/gated/scores.json.gz), [record/gated/manifest.json](record/gated/manifest.json),
  [record/gated/run.log](record/gated/run.log).
- **Run:** `python gates/f53/run.py gates/f53/runs/main 31 40` under a light slot (1 GB); `rc=0`, 2 min 47 s (case build included);
  then `python gates/f53/evaluate.py gates/f53/runs/main`. The registration's "about 20 min" was scaled from the
  first dry script's slower loop. Dry v2, with the registered runner, also took about 3 min (`dry/run_v2/`).
- **Provenance:** `record/gated/manifest.json` hashes every input as it was during the run. That includes
  `registration.md` as queued in `#485`, and the `opentsense` package modules as queued (24 Nov, not yet committed
  when the run started). `evaluate.py`'s `provenance` check compares these hashes with the files on disk.

Summary numbers below come from `record/gated/result.json`; per-chip ranges from `record/gated/scores.json`. Values are given as top / bottom die and are means over the
10 unseen chips. "Wins" counts the chips where the field model's RMSE is below the average's, with the 95%
group-bootstrap interval below 0.

## What was tested

G106 simulated the sensors as ASAP7 ring oscillators. On the core supply it used only G97's static IR squeeze.
F53 adds a dynamic droop on top of that squeeze, and the droop follows the local power:
squeeze = static + A × 700 mV × η × p. In that formula:

- A is the peak droop as a fraction of VDD.
- η is the share of the ring's gate window spent in droop, drawn as U(0, 2η̄) per reading.
- p is the sensor's bin power over its die's largest train-split bin power.

Only the 2 of 16 sensors inside the active block droop, as in G106. The gated arm is A = 0.10 and η̄ = 0.005 (one
50 ns event in a 10 µs window). The reader is told its own inflated noise.

## 1. Verdict bars

| Bar (registration) | Result | Holds |
|---|---|---|
| Gated arm: wins on ≥ 9 of 10 chips, both dies | 10 / 10 | yes |
| Gated arm: mean field RMSE ≤ 1.0 K per die | 0.619 / 0.560 K | yes |
| Validity: can-fail arm (A 0.20, η̄ 0.05) wins on ≤ 2 chips per die | 0 / 0 (field RMSE 3.65 / 3.47 K) | yes |
| Validity: G106 parity, chips 21-30, salt 106 | 0.2787421800606584 / 0.3209466191934078 K, both exact | yes |

The chips drew 5 TT, 3 SS and 2 FF corners (`corners`). In the gated arm, per-chip field RMSE was 0.28-0.31 K on
the SS chips and 0.63-0.89 K on the TT and FF chips (`record/gated/scores.json`).

## 2. Reference arms

| Arm | Wins | Field RMSE (K) | Field bias (K) | Told noise (K) |
|---|---|---|---|---|
| Regulated supply (G106) | 10 / 10 | 0.288 / 0.347 | -0.15 / -0.17 | 0.56 |
| Static squeeze only (A = 0) | 10 / 10 | 0.461 / 0.442 | +0.30 / +0.21 | 0.90 |
| **Gated (A 0.10, η̄ 0.005), told inflated** | 10 / 10 | **0.619 / 0.560** | +0.49 / +0.42 | 1.19 |
| Gated, told the regulated noise | 10 / 10 | 0.645 / 0.567 | +0.48 / +0.36 | 0.56 |
| Gated, second droop seed (noise floor) | 10 / 10 | 0.622 / 0.562 | +0.49 / +0.41 | 1.18 |

The average's RMSE is 3.21 / 2.98 K in every arm. The second droop seed moves the field RMSE by at most 0.003 K, so
the droop draw adds very little noise. Total squeeze (static plus droop) on the inside sensors in the gated arm: mean 0.69 mV, 90th
percentile 1.18 mV, maximum 1.46 mV (`droop_mV`).

## 3. The sweep (reported, not gated)

Wins and field RMSE per die, with the reader told its inflated noise:

| η̄ \ A | 0.01 | 0.02 | 0.05 | 0.10 | 0.20 |
|---|---|---|---|---|---|
| 0.005 | 10/10, 0.47/0.45 | 10/10, 0.49/0.46 | 10/10, 0.54/0.49 | **10/10, 0.62/0.56** | 10/10, 0.73/0.70 |
| 0.02 | 10/10, 0.52/0.47 | 10/10, 0.58/0.53 | 10/10, 0.76/0.70 | 10/10, 1.07/1.04 | 10/10, 1.82/1.74 |
| 0.05 | 10/10, 0.61/0.56 | 10/10, 0.74/0.70 | 10/10, 1.31/1.25 | 10/9, 2.19/2.12 | 0/0, 3.65/3.47 |

The field model keeps its ranking against the average up to A × η̄ ≈ 0.005. Its RMSE passes 1 K at about
A × η̄ = 0.002 (A 0.10, η̄ 0.02: 1.07 / 1.04 K). When the reader is told the regulated noise instead, its RMSE is within 0.035 K of these
values wherever it still wins on every chip. At A 0.10 / η̄ 0.05 that reader wins on only 6 / 8 chips
(2.26 / 2.26 K).

## What it means

A droop that follows local power, at one 50 ns event per 10 µs window and 10% peak, on top of G97's static squeeze,
raises G106's field error from the regulated supply's 0.29 / 0.35 K to 0.62 / 0.56 K (0.46 / 0.44 K with the static
squeeze alone). It does not overturn the field model's lead over the average. The error is
mostly a positive bias (+0.49 / +0.42 K, from static squeeze plus droop): a lower supply slows the ring, so the
sensor reads hot. The sweep shows where this stops: at
A × η̄ at about 0.002 the field RMSE passes 1 K, and at 0.01 the field model no longer beats the average.

## Not claimed

The droop is a statistical model on G106's harness, not a transient PDN simulation. η̄ is derived from one assumed
event rate, and A and η̄ enter only as their product. Only the 2 sensors inside the active block droop. ASAP7's ring
sensitivity applies. The test uses G84's cases and power maps.
