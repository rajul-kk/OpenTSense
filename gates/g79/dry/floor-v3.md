# G79 noise floor v3 and v3b on the frozen modal plant (23 Nov 2026)

Plant: the v2 freeze (`runs/step-deck-v2`, plants sha `32d273d5…`), which passed the full step deck
([deck-full-v2.md](deck-full-v2.md)). Records: [record/floor-v3.json](record/floor-v3.json.gz) (finite quasi-static
grid) and [record/floor-v3b.json](record/floor-v3b.json) (Amendment 4: closed rail-only endpoint; it also carries
the v3 grid side by side in `grid_comparison`, identical to floor-v3.json).

## Adequacy

| Check | v3 | v3b | Source (`adequacy`) |
|---|---|---|---|
| Modal train RMSE ≤ 0.1 K | 0.0345 K | 0.0345 K | `modal_train_rmse` |
| Conditional train LOO ≤ 0.1 K per program | pass | pass | `conditional_train_loo_rmse` |
| Every selected setting interior | **fail**: xgboost fold QS sigma at the 1000 K edge | pass: xgboost selects rail-only | `settings_interior` |
| **Adequacy / comparison interpretable** | **false / false** | **true / true** | `pass`, `comparison_interpretable` |

Kalman tau is 40 ms in every fold and all-cal (grid 0.25-320 ms); QS sigma 3, 10, 3 K and 6 K (all-cal)
(`held_out_from_tuning`, `recipe_selected_on_all_cal`). The xgboost QS score at 1000 K and at rail-only differs by
3.4e-10 W/bin, so the amendment changes the adequacy flag, not the comparison.

## Paired comparison, held-out buried-bin power RMSE (seeds 61-70, after 5 ms; `pairs_by_program`, `noise_floor`)

| Program | Quasi-static (mW/bin) | Kalman (mW/bin) | Kalman reduction |
|---|---:|---:|---:|
| depthconv | 1.347 | 1.613 | −19.8% |
| slre | 3.038 | 1.917 | +36.9% |
| wikisort | 1.970 | 1.918 | +2.7% |
| xgboost | 2.571 | 1.714 | +33.3% |
| **Pooled, equal program weight** | 2.231 | 1.790 | **+13.3%** |

- One-sided 95% program-bootstrap lower bound: **−6.5%** (−0.027 mW/bin); between-program SD 26.9 pp; paired noise
  sweep SD 1.25 pp. Under G79's decision rule (≥ 10% mean and lower bound > 0) **the dry data would fail on the
  lower bound** (`clears_dry_10pct_rule: false`), with the mean above 10% (`mean_reaches_10pct: true`).
- The spread is between programs, not noise: the sweep SD is 21× smaller than the between-program SD. With four test
  programs the gated lower bound will be about as wide.
- L76 controls (`L76`): tau ×0.5 gives +10.8% (lower −11.5%), tau ×2 +12.9% (lower −5.1%), zeroed buried power
  −1,171%.

## Filter consistency (`diagnostics`, 16,420 scored draws; NIS/NEES from the scored filter, parity 0.0)

| Arm | NIS in 95% band | NEES in 95% band |
|---|---:|---:|
| Kalman (d = 18 / 5) | 92.4% | 79.6% (15.2% above) |
| Quasi-static, finite sigma (d = 18) | 5.2% (94.9% below) | 55.2% (41.6% below) |
| Quasi-static, rail-only (xgboost, d = 2) | 98.8% | |

The Kalman filter is close to consistent on innovations and slightly overconfident on the coefficients. The
quasi-static arm is strongly underconfident: its effective sigma inflates the temperature noise to absorb the
steady-state model error.

L87 residual diagnostics on cal: 9,368 of 19,520 correlation tests exceed the 99% Bonferroni band (reported,
`vetoes_adequacy: false`). Adding a fifth mode (tau1/2) improves cal RMSE by 0.0045 K, under the 0.01 K margin, so
the four-mode bank is parsimonious.

## Cost

v3b 21 s on the host (`wall_s`); v3 took 19 s at 178 MiB peak RSS (run log, not in the record).

## For the bar

The registered decision rule stands unchanged (draft, "Decision-rule form"). Its noise-floor check holds: 3× the
sweep SD is 3.75 pp, under the 10% margin. The prediction for the sealed test, from these numbers, is FAIL on the
lower bound unless the test programs vary less between each other than cal does.
