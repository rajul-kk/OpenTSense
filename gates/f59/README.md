# F59: G107's buried-die sensor budget with backside power delivery (RQ3) — **D1 FAIL, D2 PASS** (valid)

- **Date:** 30 Nov 2026
- **Verdict:** **D1 FAIL, D2 PASS.**
  - D1: two uniform buried sensors no longer meet G107's absolute accuracy on a bulk-free BSPDN logic die. Their
    RMSE is 1.07 K (independent offsets) and 1.04 K (correlated), against 0.65 / 0.69 K.
  - D2: placement recovers the budget. Four greedy-placed buried sensors give 0.41 / 0.47 K. Two greedy sensors give
    0.60 K, 0.38 K better than eight uniform ones.
  - The result is valid: every check holds (`result.json` `valid: true`).
- **Registration:** [registration.md](registration.md) (queued `#498` before the single run; sha256 `415f6ae8…`,
  equal to the hash in the run's manifest).
- **Record:** [record/gated/result.json](record/gated/result.json.gz) (sha256 `a1ecb8f4…`),
  [scores.json](record/gated/scores.json.gz), [manifest.json](record/gated/manifest.json),
  [g107_gated.json](record/gated/g107_gated.json.gz) (every G107 run on the gated arm), [run.log](record/gated/run.log)
  (`run.sh`, 3D-ICE, evaluation), [run_py.log](record/gated/run_py.log.gz).
- **Run:** `bash gates/f59/run.sh gates/f59/runs/main` (heavy slot; PACT captures and 3D-ICE), then
  `python gates/f59/run.py gates/f59/runs/main` (medium slot, 05:18 to 06:03 by file times; the last arm reported 2,701 s
  cumulative), then `python gates/f59/evaluate.py gates/f59/runs/main`.

All numbers below come from `record/gated/result.json`. The G107 metric is the buried die's field-model RMSE on chips
31-40 (unseen), group median per chip, mean over the 10 chips.

## What was tested

Every benchmark stack keeps the logic die's bulk silicon, which spreads heat sideways. Backside power delivery
(BSPDN) thins that die to about 1 µm and puts the power network under it. F59 changes only the logic die (G71 `bot`,
S2 `base`):
- it is thinned to 1 µm of silicon;
- it is turned frontside up;
- it gets a 3 µm backside power layer (k 10 W/m K) and no carrier.

Thicknesses and k are assumed (`draft.md`). G107's sensor budget is then rerun, and G110's estimators are rescored.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| Frontside parity: F59's path rebuilds G84's v1 and G110's v2-g71 / v2-s2 case sets bit for bit | yes |
| Plumbing: F59's solver vs the arm's own PACT solve, every die, max <= 0.005 K | 0.0050 K (all dies) |
| 3D-ICE vs PACT on the gated g71 capture, buried die: max <= 0.50 K and <= 1.5% of the peak | 0.429 K at 88.4 K peak (0.49%) |
| 3D-ICE record names this run's capture (`ref_sha256` 51bdc4ab…) | yes |
| Field moved: g71 bot peak rise 50.46 -> 88.41 K (> 5 K and > 10%); s2 base 40.68 -> 43.46 K (> 1 K and > 2%); the rule does not trip on frontside vs itself | yes |
| G107 integrity: case set, sites, buried die, noise equal the dry record; chips 31-40, salt 107, `ring_osc`, both offset models, all 200 runs, every RMSE finite, inputs unchanged | yes |
| Sanity: field model beats the average (CI < 0) for the five listed sets, every chip and offset model | yes |
| G110's sanity controls on both BSPDN stacks: field_model - average peak CI < 0; ridge_map_a10000 - ridge_map CI > 0 | g71 -7.32 [-7.68, -6.83], +4.76 [4.47, 5.27]; s2 -2.91 [-5.80, -0.58], +2.63 [0.71, 5.26] |
| All four arms present; input sha256s equal start and end | yes |

## 2. Decisions (gated arm: no carrier, k 10)

| Decision | Part | Bar | Value (K) | Pass? |
|---|---|---|---|---|
| D1 | `bot2/uniform`, independent | <= 0.65 | 1.073 | no |
| D1 | `bot2/uniform` - `bot8/uniform`, independent | <= +0.25 | +0.086 | yes |
| D1 | `bot2/uniform`, correlated (0.8, 3 mm) | <= 0.69 | 1.039 | no |
| D1 | `bot2/uniform` - `bot8/uniform`, correlated | <= +0.25 | +0.025 | yes |
| D2 | `bot2/greedy_a` - `bot8/uniform`, independent | <= -0.25 | -0.384 | yes |
| D2 | `bot2/greedy_a`, independent | <= 0.75 | 0.603 | yes |
| D2 | `bot2/uniform` - `bot2/greedy_a`, independent | >= 0.25 | 0.470 | yes |
| D2 | `bot4/greedy_a` - `bot8/uniform`, independent | <= -0.25 | -0.578 | yes |
| D2 | `bot4/greedy_a`, independent | <= 0.65 | 0.408 | yes |
| D2 | `bot4/greedy_a` - `bot8/uniform`, correlated | <= -0.25 | -0.549 | yes |
| D2 | `bot4/greedy_a`, correlated | <= 0.69 | 0.465 | yes |

D1 fails on its absolute parts only. Uniform layouts are all about 1 K whatever their count (`bot8` 0.99, `bot2` 1.07).
On the frontside stack (G107, chips 21-30), uniform layouts were 0.35-0.48 K. Thinning removes the sideways spreading,
so sparse uniform sensors miss the hot spots.

## 3. G107 buried RMSE per arm (mean over chips 31-40, K; independent / correlated)

| Arm | bot8/uniform | bot2/uniform | bot2/greedy_a | bot4/greedy_a |
|---|---|---|---|---|
| gated (no carrier, k 10) | 0.986 / 1.014 | 1.073 / 1.039 | 0.603 / 0.651 | 0.408 / 0.465 |
| k 3 | 1.018 / 1.048 | 1.094 / 1.051 | 0.607 / 0.673 | 0.465 / 0.529 |
| k 30 | 0.971 / 1.006 | 1.034 / 0.996 | 0.571 / 0.637 | 0.401 / 0.462 |
| 50 µm carrier | 0.445 / 0.563 | 0.485 / 0.551 | 0.358 / 0.388 | 0.298 / 0.372 |

The backside layer's k barely matters (k 3 to 30 moves every set by under 0.07 K). A 50 µm silicon carrier brings
the budget most of the way back to the frontside values (g71 buried peak rise 60.11 K instead of 88.41 K).

## 4. G110's estimators on the BSPDN stacks (reported; test split, logic die, mean group median peak error, K)

| Stack / arm | average | field_model | bayes_ref | ridge_map | mlp_3seed |
|---|---|---|---|---|---|
| g71 gated | 9.906 | 2.581 | 11.828 | 2.810 | 2.411 |
| g71 carrier50 | 5.286 | 0.263 | 3.324 | 0.281 | 0.278 |
| s2 gated | 3.639 | 0.733 | 0.991 | 0.734 | 0.530 |
| s2 carrier50 | 3.210 | 0.462 | 0.691 | 0.453 | 0.399 |

G110's frontside g71 values were field_model 0.132 K and ridge_map 0.143 K (`gates/g110/README.md`). On the gated
arm, peak errors are about 20x higher on g71, and the ranking holds:

| Contrast (gated arm) | g71 | s2 |
|---|---|---|
| 1a ridge_map - field_model, peak | +0.228 [-0.064, 0.759] | +0.002 [-0.065, 0.082] |
| 1b ridge_map - bayes_ref, pow_rel | -0.0104 [-0.0191, -0.0021] | -0.0161 [-0.0280, -0.0042] |
| 2 mlp_3seed - ridge_map, peak | -0.399 [-1.042, 0.334] | -0.205 [-0.508, 0.070] |

The registration disclosed these G110 numbers from the dry run (deterministic harness), so they are reported, not
gated.

## What it means

On a bulk-free BSPDN logic die, the buried die's field is much sharper (g71 peak rise 88 K vs 50 K). G107's
two-uniform-sensor budget no longer reaches its absolute accuracy, and adding uniform sensors (up to 8) does not
help. Placement does: two or four greedy-placed sensors recover sub-0.65 K RMSE on both offset models. The design
rule moves from "two sensors anywhere" to "place them".

**Not claimed:** assumed effective isotropic layers, thicknesses and k; no carrier in the gated arm; no PDN
electrical model (IR drop is F60); only the logic die changes; steady state; one sensor class. G107's frontside
numbers are from chips 21-30, F59's from chips 31-40.
