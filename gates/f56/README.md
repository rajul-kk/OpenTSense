# F56: G110's estimator verdicts with glitch power in the benchmark maps (RQ2) — **PASS** (valid)

- **Date:** 30 Nov 2026
- **Verdict:** **PASS.** On the gated `regional` arm, all eight registered parts hold on both stacks:
  - contrast 1a still ties;
  - contrast 1b still holds;
  - logic-die peak errors stay inside both budgets.

  Every validity check holds (`result.json` `valid: true`). The reported `total` arm is valid too and passes the
  same parts.
- **Registration:** [registration.md](registration.md) (queued `#513` before the single run; sha256 `ba90dd1f…`,
  equal to the hash the run recorded).
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `cbbf31aa…`),
  [scores.json](record/gated/scores.json), [per_case.npz](record/gated/per_case.npz) (every scored unit's per-case
  metrics), [manifest.json](record/gated/manifest.json), [run.log](record/gated/run.log.gz).
- **Run:** `python gates/f56/run.py gates/f56/runs/main` (medium slot, 07:10 to 07:32, 1,268 s; builds at the default
  thread count, scoring limited to 4 BLAS threads), then `python gates/f56/evaluate.py gates/f56/runs/main`.

All numbers below come from `record/gated/result.json` and `scores.json`. The statistic is the logic die's (g71
`bot`, s2 `base`) peak error on the test split, as the mean over the 4 test groups of each group's median. CIs are
G110's paired group bootstrap (10,000 resamples, seed 0).

## What was tested

Every benchmark power map is zero-delay, so it has no glitch power. G96 measured how much glitches add, for one
window per design: Ibex x1.172 and TPU x1.236 in total, unevenly by tile. F56 rebuilt G109's v2-g71 and v2-s2 case
sets through G84's unchanged builder in two ways:
- `total`: the budgets are scaled, and the TPU tiles get their own factors;
- `regional` (gated): as `total`, plus each Ibex 4 x 4 region's toggles x its own factor.

G110's 11 estimators were then fitted on train and scored once on test. One measured window's glitch pattern stands
for every window.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| G84's path rebuilds G109's v2-g71 and v2-s2 sha256s; the unit-factor build equals it in every array | yes, both stacks |
| Front scored through F56's runner reproduces G110's recorded test summaries (all 11 estimators and `mlp_3seed`) | max difference 0.0 |
| Factors equal those recomputed from G96's maps; G96 tile pooled 8 x 8 = G81b region per instance | yes; 0 of 48,798 mismatched |
| Location files identical; G96 TPU map vs G100 W1 correlation >= 0.9999 | yes |
| Plumbing < 0.01 K; TPU budget constant restored; every power bin >= 0; non-power arrays equal front | 0.0050 K; yes |
| CPU block ratio 1.172 +- 1%; g71 W1 block ratio 1.236 +- 1% | 1.17203; 1.23617 |
| Counts (240 train, 80 test, 4 groups); every per-case metric, contrast and CI finite | yes |
| Sanity on regional: ridge_map_a10000 - ridge_map >= 3 x control floor SD, CI > 0 | g71 +3.94 [3.07, 4.81]; s2 +2.36 [0.53, 5.13] |
| Sanity on regional: field_model - average < 0, CI < 0 | g71 -5.66 [-6.91, -4.42]; s2 -2.65 [-5.10, -1.00] |
| Inputs unchanged start to end (incl. every file G84 read); evaluator, registration, G110 runner and record as recorded | yes |

On the cal split, the runner's dry check had s2 regional missing both sanity controls (disclosed in the
registration). On test, both hold.

## 2. Decision (regional arm)

| Part | Stack | Bar | Value | Pass? |
|---|---|---|---|---|
| 1a abs(ridge_map - field_model) peak | g71 | < 0.0311 K | +0.0258 K [0.0178, 0.0323] | yes |
| 1a | s2 | < 0.0623 K | -0.0194 K [-0.0541, 0.0153] | yes |
| 1b ridge_map - bayes_ref pow_rel, CI < 0 | g71 | <= -0.00167 | -0.0159 [-0.0280, -0.0062] | yes |
| 1b | s2 | <= -0.00145 | -0.0048 [-0.0087, -0.0012] | yes |
| min(field_model, ridge_map) peak | g71 | <= 0.17860 K (1.35 x G110) | 0.1409 K | yes |
| min(field_model, ridge_map) peak | s2 | <= 0.52421 K | 0.4688 K | yes |
| Panel best peak | g71 | <= 0.18229 K (G110 best + 0.050) | 0.1409 K (field_model) | yes |
| Panel best peak | s2 | <= 0.53151 K (G110 best + 0.150) | 0.4264 K (mlp_3seed) | yes |

g71's 1a CI excludes 0 (field_model is 0.026 K better than ridge_map). The difference is still under 3 x G110's
floor SD, so by G110's rule the pair ties.

## 3. Peak error per estimator (logic die, test, K)

| Estimator | g71 zero-delay | g71 total | g71 regional | s2 zero-delay | s2 total | s2 regional |
|---|---|---|---|---|---|---|
| field_model | 0.132 | 0.140 | 0.141 | 0.412 | 0.486 | 0.488 |
| ridge_map | 0.143 | 0.151 | 0.167 | 0.388 | 0.468 | 0.469 |
| mlp_3seed | 0.150 | 0.191 | 0.182 | 0.382 | 0.445 | 0.426 |
| bayes_lw | 0.676 | 0.707 | 0.537 | 1.117 | 1.281 | 1.033 |
| bayes_power | 0.702 | 0.711 | 0.525 | 1.092 | 1.247 | 0.992 |
| bayes_ref | 2.080 | 2.496 | 2.605 | 0.614 | 0.689 | 0.583 |
| average | 4.499 | 5.775 | 5.802 | 2.942 | 3.452 | 3.140 |

The zero-delay columns are F56's `front` arm. They equal G110's record exactly.

## 4. Reported contrasts (G110-style verdicts)

| Arm | 1a g71 | 1a s2 | 1b g71 | 1b s2 | 2 g71 | 2 s2 |
|---|---|---|---|---|---|---|
| zero-delay | +0.011 ties | -0.023 ties | -0.0074 holds | -0.0029 holds | +0.007 ties | -0.007 ties |
| total | +0.011 ties | -0.018 ties | -0.0126 holds | -0.0034 holds | +0.040 ties | -0.023 ties |
| regional | +0.026 ties | -0.019 ties | -0.0159 holds | -0.0048 holds | +0.015 ties | -0.042 ties |

## What it means

Adding G96's measured glitch power, including its uneven pattern across the Ibex regions, keeps G110's verdicts on
both stacks:
- field_model and ridge_map still tie on peak error;
- ridge_map still beats bayes_ref on power error, by a larger margin than without glitches;
- logic-die peak errors rise within the budgets: field_model +7% on g71 and +19% on s2, ridge_map +16% and +21%.

The prediction was a FAIL on s2: the cal-split rise was field_model x1.69. That did not happen on the test programs
(x1.19). `total` vs `regional` separates the two effects:
- on s2, almost all of the rise comes from the power growth itself (field_model 0.486 K total, 0.488 K regional);
- on g71, the regional pattern adds to ridge_map's error (0.151 K total, 0.167 K regional), but not to field_model's.

**Not claimed:** one window's per-tile pattern stands for every window; full-swing toggle counting as in G96; TT
only; no delay-aware Ibex timelines (draft arm B not run).
