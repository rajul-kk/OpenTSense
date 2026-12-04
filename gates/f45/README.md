# F45 (G87): Wrong Thermal Model, and Does Calibrating It Help? (RQ3) — **PASS**

- **Date:** 25 Nov 2026
- **Verdict:** **PASS**.
  - On all 3 off-grid parametric worlds, the registered calibration beats re-centring on buried `pow_rel` beyond
    3× the floor, with CIs excluding 0.
  - It is non-inferior on the 3D-ICE world.
  - All 4 controls fail as intended.
- **Registration:** [registration.md](registration.md). Owner decisions: `goals.md` rows 20 and 21. Queued #422,
  with review-round-2 fixes in #424, before the single sealed run.
- **Record:**
  - [record/gated/result.json](record/gated/result.json) (sha256 `38834ac1…`);
  - [record/gated/started.json](record/gated/started.json), the seal marker written before any test split was read,
    whose input hashes equal those in `result.json`;
  - [record/gated/run.log](record/gated/run.log).
- **Run:** `python gates/f45/run.py gates/f45/runs/gated`, medium slot, `OMP_NUM_THREADS=4`, `rc=0`, 48.9 s
  (`wall_s`). Peak RAM was not sampled (slot 2.5 GB).

All numbers below come from `record/gated/result.json`. Unless stated otherwise:
- the estimator is `ridge_map`, the die is `bot` (buried) and the metric is `pow_rel`;
- each statistic is the mean over the 4 test programs (`matmult-int`, `md5sum`, `nsichneu`, `qrduino`) of the
  per-program median;
- CIs are 95% group-bootstrap intervals (10,000 resamples, seed 0);
- floors (registration §4) are `pow_rel` 0.0038 and peak 0.0953 K, with k = 3.

## 1. Bars

| World | Primary: calibrated − re-centred | Class | Control: control − calibrated | Fails |
| --- | --- | --- | --- | --- |
| `x7_h0.85` | −0.0411 [−0.0505, −0.0327] | better | +1.1263 [+0.9262, +1.3051] | yes |
| `x3.5_h1.2` | −0.0877 [−0.0943, −0.0826] | better | +0.1691 [+0.1495, +0.1889] | yes |
| `x0.6_h0.8` | −0.0860 [−0.1084, −0.0637] | better | +0.7461 [+0.5891, +0.9045] | yes |
| `ice_r13_h1` | +0.0001 [−0.0001, +0.0002] | non-inferior (upper CI < 0.0114) | +0.0754 [+0.0632, +0.0842] | yes |

`run.verdict`: every control is `worse`, the primary is `better` on all 3 parametric worlds and `non_inferior` on
`ice_r13_h1`, so the verdict is PASS.

## 2. Scores per arm (`scores`)

| World | uncalibrated `pow_rel` / peak K | re-centred | calibrated | control |
| --- | --- | --- | --- | --- |
| `x7_h0.85` | 0.332 / 0.233 | 0.131 / 3.330 | **0.090 / 0.152** | 1.217 / 12.81 |
| `x3.5_h1.2` | 1.229 / 0.537 | 0.185 / 1.635 | **0.098 / 0.143** | 0.267 / 1.795 |
| `x0.6_h0.8` | 0.502 / 0.338 | 0.216 / 6.146 | **0.130 / 0.108** | 0.876 / 11.32 |
| `ice_r13_h1` | **0.078** / 0.137 | 0.083 / 0.435 | 0.083 / 0.139 | 0.158 / 0.451 |

Peak contrast (reported only, calibrated − uncalibrated, floor 0.0953 K):

| World | Diff K [CI] | Class |
| --- | --- | --- |
| `x7_h0.85` | −0.080 [−0.185, +0.060] | tie |
| `x3.5_h1.2` | −0.393 [−0.672, −0.082] | better |
| `x0.6_h0.8` | −0.231 [−0.318, −0.159] | tie (under 3 × floor, CI excludes 0) |
| `ice_r13_h1` | +0.001 [−0.010, +0.010] | tie, non-inferior |

## 3. What the calibration found (`theta`, `weights`, `nearest`)

| World | True (R'', HTC ×) | theta-hat | Blend weights | Nearest grid world |
| --- | --- | --- | --- | --- |
| `x7_h0.85` | 7, 0.85 | 6.61, 0.853 | r5_h1 0.33, r5_h0.7 0.27, r10_h1 0.22, r10_h0.7 0.18 | `r13_h1` (nominal) |
| `x3.5_h1.2` | 3.5, 1.2 | 3.31, 1.198 | r2p5_h1.4 0.32, r2p5_h1 0.28, r5_h1.4 0.22, r5_h1 0.19 | `r10_h1.4` |
| `x0.6_h0.8` | 0.6, 0.8 | 0.97, 0.800 | r1p2_h0.7 0.53, r1p2_h1 0.32, r0p3_h0.7 0.09, r0p3_h1 0.06 | `r0p3_h0.7` |
| `ice_r13_h1` | nominal stack, 3D-ICE truth | 13.33, 0.997 | r13_h1 0.99, r13_h0.7 0.01 | `r13_h1` |

## 4. Reading

- **Calibrating from cal readings alone works on the parametric worlds.** The HTC estimate is within 0.4% on all
  three. The bond estimate is within 6% on `x7` and `x3.5` (6.61 vs 7, 3.31 vs 3.5), but 62% high on `x0.6`
  (0.97 vs 0.6). The low-bond end was the least identifiable in the dry too: v6a recovered `r1p2` (R'' 1.2) as 1.20–1.60 from cal means and 1.51–1.63 from train means
  (`dry/means-v6a.json`). Calibration still cuts `pow_rel` by 31–47% against re-centring (0.090 vs 0.131, 0.098 vs
  0.185, 0.130 vs 0.216).
- **Why a continuous blend rather than a grid pick (dry evidence; the sealed run scored no nearest-pick arm).** In dry
  v5 and v6b the nearest-pick arm fell short of 3× floor on interior worlds or lost to re-centring (draft §v5, §v6b).
  In the sealed run the `nearest` field shows the same pattern: the nearest grid world by train-mean readings was
  nominal for `x7_h0.85` and `r10_h1.4` for `x3.5_h1.2`, neither close to the truth. That pick matches cal against
  train means, so its error mixes the discrete pick with the 1.22 K workload gap (dry v6a); which one dominates is
  untested.
- **Re-centring fixes power but not the field.** On every parametric world the re-centred peak error (1.6–6.1 K) is
  worse than doing nothing (0.23–0.54 K). Calibrated peak error is 0.11–0.15 K.
- **The 3D-ICE world is invisible to this calibration.** theta-hat lands on nominal (weight 0.99 on `r13_h1`), so the
  calibrated arm equals re-centring on power there (+0.0001; on peak it matches uncalibrated, 0.139 vs 0.137 K). Uncalibrated is the best arm on power there (0.078 against 0.083).
  Post hoc, on the cal split only (`record/gated/posthoc-ice-calgap.txt`): the 3D-ICE world's cal-mean readings differ
  from r13's by 0.124 K (L2 over 16 sensors), against 1.845 K for the smallest bond step (r10 vs r13, same file). So the cal
  readings carry too little of the solver difference (up to 0.46 K in T, `ice_vs_pact_max_K` in
  `record/2026-11-25_worlds/ice_r13_h1.json`) for this calibration to resolve. Nominal is also the top bond tier, the
  edge of the search box. This is the expected null (registration §5), not evidence that the solvers agree.

## 5. Limits

- 4 test programs per world, so every CI rests on 4 groups.
- One estimator (`ridge_map`) and one die (`bot`).
- The floor comes from 3 dev worlds × 3 fold seeds (`dry/blend-v6b.json`), not from the held-out worlds.
- All worlds share one sensor-noise realisation. A lab cal mean would carry about 0.045 K of noise over 16 sensors,
  against 1.85 K for the smallest bond step (registration §6).
- R for the 3D-ICE world is PACT's (`ridge_map` does not use R).
- Building `ice_r13_h1` compared its T with r13's on all 400 cases, test included. No estimator saw test before the
  run (registration §6).

## 6. Dry history

The dry history is in [draft.md](draft.md):
- v1–v3: tier probe;
- v4: leave-one-world-out, which showed the reflected control degenerate (equal to re-centring on 5 of 17 worlds);
- v5: out of fold, which showed that the nearest pick falls short on interior worlds;
- v6a: means only;
- v6b: the blend, plus the dev worlds.
