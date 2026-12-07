# F54: G110's estimator verdicts on a floorplan of real-scale Ibex cores (RQ2) — **PASS** (valid)

- **Date:** 30 Nov 2026
- **Verdict:** **PASS.** On the gated `instance` arm, all seven registered parts hold:
  - field_model and ridge_map still tie on peak error;
  - ridge_map stays ahead of bayes_ref on power error;
  - both lead average and bayes_ref with CIs below 0;
  - both peak errors fall to about half of G110's.

  Every validity check holds (`result.json` `valid: true`). The reported `uniform` arm is valid and passes the same
  parts.
- **Registration:** [registration.md](registration.md) (queued `#516` before the single run; sha256 `53b05a1c…`,
  equal to the hash the run recorded).
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `9289ca13…`),
  [scores.json](record/gated/scores.json), [per_case.npz](record/gated/per_case.npz) (per-case metrics of every
  scored unit), [manifest.json](record/gated/manifest.json), [run.log](record/gated/run.log).
- **Run:** `python gates/f54/run.py gates/f54/runs/main` (medium slot, 07:29 to 07:43, 858 s), then
  `python gates/f54/evaluate.py gates/f54/runs/main`.

All numbers below come from `record/gated/result.json` and `scores.json`. The statistic is G71's buried die `bot`
peak error on the test split, as the mean over the 4 test groups of each group's median. CIs are G110's paired group
bootstrap (10,000 resamples, seed 0).

## What was tested

Every benchmark CPU die stretches one Ibex core's 4 x 4 regional activity over a 1 mm block, scaled to G71's budget.
F54 replaces that block on G71's `bot` die with 13 x 13 Ibex cores at 76.7 um pitch, each at its own TT power:
- each core's power is the window's OpenSTA power, with dynamic power scaled to the 1,400 ps clock and no budget
  scaling (block 0.46 to 0.72 W per case);
- every core runs the case's program at a seeded window offset, and a seeded 25% of cores run idle windows;
- `instance` (gated) places each window's per-instance power at real coordinates; `uniform` spreads each core's power
  evenly.

The case sets are G109's v2-g71 plus the field of the power change. That field is checked against a direct solve of
every case. G110's 11 estimators were fitted on train and scored once on test.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| G109's `g71.npz` is the registered case set; G84's rebuild reproduces its sha256 (solver calls 1, 4 x 100, basis) | yes |
| Scoring G109's `g71.npz` through F54's runner reproduces G110's g71 test record (all 11 estimators and `mlp_3seed`) | max difference 0.0 |
| Parse: 419 windows (19 programs x 20, 39 idle); max abs(map / report total - 1); bins >= 0 | 2.0e-6; yes |
| G84's stretched block vs the rebuild's `bot` maps; its bins vs G109's stored bins | 0 W; 1.4e-8 W |
| Block power vs the 169 scheduled cores' totals (instance / uniform); arm totals equal | 8.9e-16 / 2.4e-15 W; 2.2e-15 W |
| Cores inside the block; dP zero outside; other arrays and `top` bins equal G109's | yes, both arms |
| Superposed T vs direct solve, all 400 cases, both dies (instance / uniform) | 6.95e-6 / 7.05e-6 K |
| Sensor-noise residual equals G109's (instance / uniform) | 1.91e-6 / 1.91e-6 K |
| Counts (240 train, 80 test, 4 groups), unit sha256 and group order; every metric, contrast and CI finite | yes |
| ridge_map and field_model predictions differ (max abs peak difference) | 0.061 K |
| Sanity: ridge_map_a10000 - ridge_map >= 0.057276 K, CI > 0 | +3.09 K [2.54, 3.73] |
| Inputs unchanged start to end (including 419 reports and every file G84 read); evaluator, registration, G110 runner and record as recorded | yes |

## 2. Decision (`instance` arm)

| Part | Bar | Value | 95% CI | Pass? |
|---|---|---|---|---|
| 1a abs(ridge_map - field_model) peak | < 0.0311 K | -0.0031 K | [-0.0123, 0.0041] | yes |
| 1b ridge_map - bayes_ref pow_rel | <= +0.00167 | -0.0026 | [-0.0035, -0.0016] | yes |
| field_model - average peak | < 0, CI < 0 | -4.317 K | [-5.201, -3.540] | yes |
| field_model - bayes_ref peak | < 0, CI < 0 | -1.444 K | [-1.462, -1.426] | yes |
| ridge_map - bayes_ref peak | < 0, CI < 0 | -1.447 K | [-1.467, -1.432] | yes |
| field_model peak | <= 0.132 K | 0.0681 K | | yes |
| ridge_map peak | <= 0.143 K | 0.0651 K | | yes |

1b passes with room to spare: by reviewer 2's reported classes it is "retained" (<= -0.00167 with CI upper end < 0),
and by G110's rule it "holds", as in G110.

## 3. Peak error per estimator (`bot`, test, K)

| Estimator | G109 (stretched) | floorplan `uniform` | floorplan `instance` | instance / G110 |
|---|---|---|---|---|
| ridge_map | 0.143 | 0.064 | 0.065 | 0.45 |
| field_model | 0.132 | 0.067 | 0.068 | 0.51 |
| mlp_3seed | 0.150 | 0.089 | 0.096 | 0.64 |
| bayes_lw | 0.676 | 0.531 | 0.632 | 0.94 |
| bayes_power | 0.702 | 0.659 | 0.763 | 1.09 |
| bayes_ref | 2.080 | 1.447 | 1.512 | 0.73 |
| ridge_map_a10000 | 3.167 | 3.149 | 3.154 | 1.00 |
| average | 4.499 | 4.381 | 4.385 | 0.97 |

The G109 column is F54's own scoring of G109's `g71.npz`, equal to G110's record.

## 4. Reported contrasts (G110-style verdicts)

| Case set | 1a | 1b | 2 (mlp_3seed - ridge_map) |
|---|---|---|---|
| G109 | +0.011 ties | -0.0074 holds | +0.007 ties |
| uniform | -0.003 ties | -0.0022 holds | +0.025 ties |
| instance | -0.003 ties | -0.0026 holds | +0.031 [0.009, 0.053] ties |

On `instance`, contrast 2's CI excludes 0 (the MLP is 0.031 K worse than ridge_map). That is under 3 x G110's floor
SD (0.111 K), so by G110's rule the pair ties.

`instance - uniform` peak error: field_model and ridge_map +0.001 K, mlp_3seed +0.007 K, the Bayesian estimators +0.065
to +0.10 K. A core covers 1.5 x 1.5 thermal cells, so its inner map barely matters to the best estimators.

## What it means

With real-scale Ibex cores at their own power in place of one stretched core, G110's verdicts on the buried die hold:
field_model and ridge_map tie, and both lead the Bayesian and average baselines. The floorplan's field is flatter, so
the best estimators' peak errors halve (0.13-0.14 K to 0.065-0.068 K). ridge_map's power-error lead over bayes_ref
shrinks, from -0.0074 to -0.0026, but it survives. G110's stretched-core benchmark is therefore conservative for these
two estimators.

**Not claimed:** no SRAM, uncore or interconnect power (F55); one core design at TT; window offsets and the 25% idle
share are a stated model, not a measured multi-core schedule; the TPU die keeps its stretched scale; G71 only (S2's
500 um grid cannot resolve a floorplan).
