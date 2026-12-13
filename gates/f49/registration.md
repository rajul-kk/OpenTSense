# F49 Registration: G110's estimators on S2's DRAM dies with real DRAM traffic

Written **27 Nov 2026** after the train/cal dry runs (`draft.md`, `dry/banks-v3/`, `dry/est-v2/`) and **before** any
DRAM energy of a test program is computed or any test case is scored. Bars set by the owner on 27 Nov (option B: S2's
1.5 W per DRAM die, shape and variation from real traffic; an absolute usability bar, ratios reported).

## 1. Sealing and the single pass

- No test program's DRAM energy exists before the run: `dry/banks.py main` refuses test programs, and `dry/est-v2`
  kept the seeded maps for them and scored train programs only.
- The sealed run is one command, `python gates/f49/run.py gates/f49/runs/gated`, run once after this file,
  [run.py](run.py) and [../../tests/test_f49_run.py](../../tests/test_f49_run.py) are queued. It is never re-run to
  pass: `run.py` refuses to start when `result.json` exists. A crash is resumed (per-program energies are kept; case
  sets are always rebuilt) and noted in the README.
- Pre-seal checks run on train/cal only and stop the run before any test program is touched: train/cal energies
  equal `dry/banks-v3` bit for bit, and the seeded rebuild equals G109's S2 sha. A stop there opens nothing sealed,
  so the cause may be fixed and the command run again (noted in the README).

## 2. Inputs

| Input | Pin |
|---|---|
| Program split | `gates/g84/dry/cases.json` (G84's, sha checked by `make_cases.py`); test = matmult-int, md5sum, nsichneu, qrduino |
| CPU activity | G109's TT timelines, `gates/g81b/runs/g109-ibex-tt` (as G109/G110) |
| DRAM request traces | `gates/g81e/runs/step1-main/<prog>/req.txt.gz` (sha per program recorded in each `banks/<prog>.json`) |
| DRAM energy model | `gates/g81f/dry/fit_energy2.json` (G81f's refit) |
| Seeded S2 set | must rebuild to G109's S2, CaseSet sha `f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32` |
| Estimators | `opentsense/bench/learned.py` REGISTRY, G110's frozen settings: `average`, `field_model`, `bayes_ref`, `ridge_map` |

## 3. Arms

- `seeded`: G109's S2 set (synthetic DRAM-die maps, 1.5 W per die, +-15% per case).
- `real`: the same set with F49's DRAM maps on d0-d7: per-window, per-bank energy (8 banks + IO) from G81f's chain at
  G109's TT clock, each die its own controller schedule (seed d+1), placed on the die footprint, one factor putting
  the train-median program's mean die power at 1.5 W (fitted on train programs only).
Same seed, same sensors, same noise stream; only the DRAM-die power maps differ.

## 4. Gate

Statistic (G110's): fit on train, score test; per die, mean over the 4 test programs of each program's median per-case
error (`g110/run.py::_score_seen`, `group_medians`).

| Bar (owner, 27 Nov) | Estimator | Dies | Threshold |
|---|---|---|---|
| Peak temperature error | `ridge_map` | every DRAM die d0-d7 | <= 0.5 K |
| Power-map relative error | `ridge_map` | every DRAM die d0-d7 | <= 0.35 |

Sealed controls (each can fail; any failure makes the verdict INCONCLUSIVE):
1. every test program's energies reproduce G81f's stored per-window total and dynamic energy at 1 GHz, seeds 0-5
   (relative difference <= 1e-9; train/cal programs pass this before the seal);
2. the scored groups are exactly the 4 test programs, and every per-case ridge_map value on d0-d7 is finite (G110's
   group medians would otherwise drop them silently).
Recorded, true by construction (not a control): the `real` set's train-median DRAM die power is 1.5 W, since the
scale factor is fitted to make it so.

Verdict: **PASS** if all controls hold and both bars hold on all 8 DRAM dies; **FAIL** if all controls hold and any
bar fails on any die; **INCONCLUSIVE** on a failed control or a non-finite gate score.

Dry prediction (train CV, mean over train programs of per-program means, seeds 0-2; `dry/est-v2/tables.txt`):
ridge_map peak 0.136-0.361 K and power error 0.261-0.295 across d0-d7, so **PASS**, with a margin of 0.14 K and
0.055 at the worst die. The gated statistic uses group medians and a single train fit, so it is not the same number.

## 5. Reported, not gated

- `real` / `seeded` per die, estimator and metric (dry: 1.4-7.1x). A ratio bar (<= 1.5x) was considered and not
  chosen; the ratio is the size of what seeded maps hide.
- `bayes_ref`, `field_model`, `average` on both arms; the base die.
- Each test program's mean DRAM die power on `real`, and its controller backlog energy share.
- From the dry only (not rerun on test): the shuffle control (shuffled ~ real, so CPU-DRAM pairing does not matter)
  and the moving hot spot (median program 0-2 cells per die).
- Not in this gate: an arm at the physical LPDDR4 scale (tens of mW per die, too small to heat the stack) and the H0
  (no cache) traffic arm; both stay open in `draft.md`.

## 6. What this gate does not claim

- The bank floorplan is assumed (8 banks in a 1 x 4 layout plus an IO strip; no open DRAM layout exists), and the
  eight dies carry the same program's traffic through eight controller schedules (pseudo-channels).
- The energy model is LPDDR4 within 3.4e-4 of DRAMPower, not HBM and not silicon.
- Only the shape and variation are real; the 1.5 W scale is S2's assumption (G93).
- 4 test programs; a PASS says the estimators stay under the bars on these programs, not on DRAM workloads in general.

## 7. Cost and design checks

- Cost: energies about 5-6 min (the dry: 4 min for 16 programs), two case-set builds about 30 s each, scoring about
  20 s per arm (one fit, against the dry's 15-fit CV at 296 s). Peak RAM of the dry was not measured; G110's runner
  peaked under 1.7 GB, and the run takes a 3 GB memory slot.
- Design checks: inputs pinned and hashed, one split source, paired cases across arms, bars pinned here and in
  `run.py`, cost above, append-only `runs/gated/`, refuses a second run; small `record/`, G109's
  builder and G110's scorer unchanged; the seeded rebuild is checked by sha, resumable per program; case sets
  rebuilt; result written atomically, every number in the README cites `runs/gated/result.json`, matched watts, scale and
  estimators fitted on train only; one sealed look.

_Wording edited on 10 Dec 2026 to drop internal process notes; bars, rules, seeds and pins unchanged._
