# G79: Kalman versus quasi-static buried-power estimation on unseen programs — PASS

Registered 23 Nov 2026 ([registration.md](registration.md)) and run the same day on G84's four test programs, using
noise seeds 71-80. All numbers come from [record/result.json](record/result.json) (`verdict: PASS`, `complete: true`).
The truth run is [record/truth-test.json](record/truth-test.json), with 4 of 4 units `done` and `complete: true`.

## Verdict

| Check | Limit | Observed | Result |
|---|---|---|---|
| Mean paired reduction, `100 × (RMSE_QS − RMSE_Kalman) / RMSE_QS`, programs weighted equally | ≥ 10% | 29.5% | PASS |
| One-sided 95% program-bootstrap lower bound | > 0 | 16.9% | PASS |
| Validity: preamble handoff error against the warm steady record | < 0.05 K | 0.017 K in every program | PASS |
| Analytic control (row end, prediction, steady gain) | exact | ≤ 8.1e-15 | PASS |

The noise floor is small. The paired sweep SD is 0.93 pp (3 × = 2.8 pp), and the per-draw range is 27.5-30.8%
(`gated_comparison.summary`).

**The registered prediction (FAIL on the lower bound) was wrong.** Floor v3b on cal had a lower bound of −6.5% and a
between-program SD of 26.9 pp. On test, the between-program SD is 21.0 pp. Three of the four programs gain 35-45%,
which keeps the bootstrap bound positive even though md5sum shows no gain.

## By program

| Program | Scored slots | QS RMSE (W/bin) | Kalman RMSE (W/bin) | Reduction (mean of 10 seeds) | Within-program SD |
|---|---|---|---|---|---|
| matmult-int | 415 | 0.00427 | 0.00277 | 35.2% | 1.2 pp |
| md5sum | 405 | 0.00160 | 0.00162 | −1.5% | 3.2 pp |
| nsichneu | 451 | 0.00575 | 0.00348 | 39.5% | 1.2 pp |
| qrduino | 397 | 0.00425 | 0.00235 | 44.8% | 0.8 pp |

The plant's prediction RMSE is 0.030-0.038 K per program, and the basis projection floor is 0.0005-0.0009 W/bin
(`plant_prediction_RMSE_K_by_program`, `basis_projection_RMSE_W_per_buried_bin`).

## Reported only (not part of the verdict)

| Arm | Mean reduction | Lower bound | Pooled QS / Kalman RMSE (W/bin) |
|---|---|---|---|
| Rail noise 0% | 30.6% | 15.2% | 0.00384 / 0.00237 |
| Rail noise 1% | 30.9% | 17.2% | 0.00387 / 0.00241 |
| Rail noise 5% | 29.4% | 21.7% | 0.00451 / 0.00306 |
| Rail noise 10% | 39.8% | 36.1% | 0.00574 / 0.00344 |
| Oracle regional channel, 0% | 0.0% | −0.0% | 0.00078 / 0.00078 |
| Oracle regional channel, 2% | 0.6% | 0.2% | 0.00101 / 0.00100 |
| Temperature only (no rail) | 65.4% | 61.2% | 0.01064 / 0.00368 |

Rows come from `reported_only.amendment3_arm1_rail_noise_sweep`, `amendment3_arm2_oracle_regional` and
`temperature_only`.

- **What the Kalman arm adds:** it recovers regional power from the temperature history. When an oracle supplies the
  regional channel, the two arms tie. As rail noise grows, QS degrades faster than the Kalman arm.
- **Filter consistency** (`diagnostics.filter_consistency`):
  - NIS (d = 18): mean 19.8, 91.7% of samples inside the 95% band.
  - NEES (d = 5): mean 10.6, only 67.1% inside the band.
  - So the Kalman state covariance is overconfident even though its innovations are consistent.
- **Residual whiteness (L87):** 854 of 3,200 autocorrelation tests exceed the band. The largest is r = 0.99 at lag 1
  (matmult-int, site 6). The residuals are not white, so the model is wrong in time structure. This is reported, not
  gated.
- The BPI-style baseline was not run (registration, 23 Nov).

## Caveats

- **Few programs.** With four programs, the bootstrap bound rests on 4 units. md5sum alone shows the Kalman gain is not
  universal, and the cal program depthconv was at −19.8%.
- **Dry plant, not silicon.** Truth is 3D-ICE on the frozen modal-bank plant (plants sha `32d273d5…`, freeze
  `4bbd0ae4…`). The result says nothing about measured sensors.
- The recipe (τ 40 ms, QS σ 6 K) was fixed on tune/cal seeds before registration. Amendment 4's rail-only end point
  applies to the QS grid only.

## Cost

- Truth: 4 units in one heavy slot, 1,529 s wall, peak 1.59 GB (cgroup `memory.peak`, from `truth-test.json`).
- Scoring: 17.0 s on the host (`wall_s`).
