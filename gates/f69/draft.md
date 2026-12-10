# F69 draft: do the linear estimators survive temperature-dependent physics? (with F70: a cold plate)

Written 3 Dec 2026 (owner: "yes do these gates"), before any F69 number is computed.

## Why

Every benchmark case set (G109) is built with PACT's operator captured once at 358.15 K: conductivity fixed, no
leakage feedback. Real dies leak more when hot (our ASAP7 curve: about 3.3 %/K near 85 C) and silicon conducts less
when hot (k ~ T^-1.3). G93's sensitivities (`gates/g93/sens/leak.log`) show the physics moves: on S2 at a leakage
share of 0.25 the settled total power is about 0.82 of nominal, because S2 runs below 85 C. Nobody has asked what
this does to the estimators.

## Parts (staged; each later part runs only after the earlier one is recorded)

| Part | Physics | Solver | Cost |
|---|---|---|---|
| F69a | leakage, share 0.25 (ASSUMED, G93's middle value) on every die, `stacks.leakage` | G109's captured S2 operator in a Picard loop, T = solve(dyn + leak(T)) | minutes, CPU |
| F69b | k(T) (`k_T_exp` as G93) plus the same leakage | 3D-ICE, `thermal.run.solve_kT` | ~15 s per case per solve, Docker |
| F70 | microchannel cold plate, 1 L/min (`sens/coldplate.py`'s plate) in place of the uniform cooler | 3D-ICE | as F69b |

F69b and F70 share one 3D-ICE baseline (k fixed at 358.15 K, uniform cooler, the same `at` stack as
`capture_op.py`); a 3D-ICE variant is never compared with G109's PACT rows (the baseline's gap to G109 is reported as
a check). They rebuild the 80 cal cases first, and the 240 train cases only for an arm whose frozen result crosses
the materiality bar below.

## F69a design

- Rebuild G109's S2 case set with `gates/g84/make_cases.py` (spec_v2, stack s2) with its solver wrapped: case maps
  (not the plumbing solve, not the bin operator) go through the Picard loop (tol 0.01 K, at most 50 iterations);
  `P` is replaced by the settled bins (dyn + leak at T*). Test rows are dropped before the file is written and never
  printed or scored.
- Estimators: `field_model`, `ridge_map` (temperature), `bayes_ref` (power).
- Arms, all on the 4 cal programs: `base` (trained and scored on G109's linear rows), `frozen` (trained on linear
  train rows, scored on leakage cal rows), `refit` (trained and scored on leakage rows).
- Measured: per die peak error and RMSE (K) on the buried dies, and buried `pow_rel` for `bayes_ref`; mean over cal
  programs of the program median. Noise floor: SD of `base` over 5 redraws of the sensor noise.

## Outcome classes (fixed before computing; per estimator, on the pooled buried dies)

Material = worse than `base` by more than max(10 %, 3 noise-floor SDs).
1. `frozen` not material: **no effect** (the linear benchmark stands for this physics).
2. `frozen` material, `refit` not: **mismatch** (retraining on the right physics fixes it).
3. both material: **class breaks** (the linear estimator family is the limit).

Validity checks: share 0 through the same wrapper reproduces G109's S2 sha256 `f5e8caf0...` (train+cal content
identical); readings minus T at the sensors identical across arms (same noise stream); every case settles.

## Predictions

F69a: T is still linear in the settled power, so this is a power-prior shift (about -18 % total). `field_model`
and `ridge_map` frozen: no effect (< 10 %). `bayes_ref` frozen: mismatch (pow_rel up 20-60 %, its prior mean is the
nominal power), refit fixes it. F69b: k(T) changes the operator by a few % at S2's 15-30 K rises: no effect or
mismatch for temperature. F70: the plate is mostly a level shift (G93: base peak rise 40.1 -> 32.8 K, tilt change
< 1 K): `field_model` no effect, `ridge_map` mismatch.

## Design checks

One population: cal split; arms share programs, sensors and noise; test rows dropped before writing, never
scored; share and flow fixed here from G93's values, not tuned; per-die results reported; each class
reachable: refit can stay material; no p-value; noise floor instead.

## F69a dry result (3 Dec 2026; `dry/leak.py` -> `dry/out/leak.json`, 220 s)

Checks: share 0 through the same wrapper equals G109's S2 train+cal rows (T, P, R, readings, sensors, split); noise
streams equal (to float32 rounding, 3e-6 K); every case settled in <= 5 iterations. Leakage at share 0.25 lowers
the median total power from 20.05 W to 16.25 W (S2 runs below 85 C) and moves T by up to 6.8 K.

| Buried dies (cal) | `base` | `frozen` | `refit` | noise SD | class |
|---|---|---|---|---|---|
| `field_model` peak err (K) | 0.131 | 0.121 | 0.117 | 0.006 | no effect |
| `ridge_map` peak err (K) | 0.142 | 0.132 | 0.125 | 0.007 | no effect |
| `bayes_ref` peak err (K) | 0.193 | 0.167 | 0.171 | 0.005 | no effect |
| `ridge_map` `pow_rel` | 0.060 | 0.069 | 0.061 | 0.001 | mismatch |
| `bayes_ref` `pow_rel` | 0.060 | 0.068 | 0.061 | 0.001 | mismatch |

RMSE: no effect for all three. **F69a: leakage does not hurt temperature reconstruction (errors fall slightly, as
the dies run cooler); power reconstruction is about 14% worse when trained on leakage-free cases, and retraining on
leakage cases removes it.** Predictions: temperature right; `bayes_ref` direction right but smaller (+14%, predicted
20-60%). The share-0 check caught a first build that used the builder's
default CPU run instead of G109's (`g109-ibex-tt`); fixed via `CPU_RUN`, that run's numbers discarded.

## F69b / F70 frozen result (3 Dec 2026; `dry/ice.py` cal, `dry/ice_score.py` -> `dry/out/ice_score.json`)

3D-ICE fixed-k baseline vs G109's PACT cal rows: median max |dT| 0.023 K (`dry/gap.py`). `base` = G109 linear train
-> 3D-ICE fixed cal. k(T)+leakage moves T by 6.9 K (median max |dT|; mean 3.9 K); the plate by about 7 K.

| Buried dies (cal) | `base` | `kT_leak` frozen | `plate` frozen |
|---|---|---|---|
| `field_model` peak err (K) | 0.131 | 0.233 | 0.618 |
| `ridge_map` peak err (K) | 0.143 | 0.267 | 0.579 |
| `bayes_ref` peak err (K) | 0.195 | 0.239 | 0.568 |
| `ridge_map` `pow_rel` | 0.060 | 0.086 | 0.660 |
| `bayes_ref` `pow_rel` | 0.060 | 0.088 | 0.589 |

Material flags (`ice_score_frozen.json`, the frozen-only scoring): every estimator and metric in both arms, except `bayes_ref` RMSE under
`kT_leak` (0.246 -> 0.203, better). Both train sets (240 cases each) are being rebuilt for `refit` and the class.
Predictions so far: F69b's "no effect or mismatch" can still hold as mismatch until the refit; F70's `field_model`
"no effect" is already wrong, its `ridge_map` "mismatch" is open.

## F69b / F70 refit result (4 Dec 2026; `dry/ice_score.py` -> `dry/out/ice_score.json`, log `dry/out/ice_score.log`)

`refit` = each estimator retrained on the arm's own 3D-ICE train rows (240 cases per arm). Frozen-only run kept as
`dry/out/ice_score_frozen.json`.

| Buried dies (cal) | `base` | `kT_leak` frozen / refit | class | `plate` frozen / refit | class |
|---|---|---|---|---|---|
| `field_model` peak err (K) | 0.131 | 0.233 / 0.107 | mismatch | 0.618 / 0.139 | mismatch |
| `ridge_map` peak err (K) | 0.143 | 0.267 / 0.115 | mismatch | 0.579 / 0.150 | mismatch |
| `bayes_ref` peak err (K) | 0.195 | 0.239 / 0.267 | unclassed (lid R)* | 0.568 / 7.046 | unclassed (lid R)* |
| `ridge_map` `pow_rel` | 0.060 | 0.086 / 0.061 | mismatch | 0.660 / 0.062 | mismatch |
| `bayes_ref` `pow_rel` | 0.060 | 0.088 / 0.061 | mismatch | 0.589 / 0.061 | mismatch |

RMSE classes match peak (`bayes_ref` RMSE in both arms: unclassed (lid R), as its peak).

**F69b and F70: neither k(T) with leakage nor the cold plate breaks the data-driven estimators.** Trained on cases with
the right physics, `field_model` and `ridge_map` return to `base` or better, in temperature and power. Every
estimator's power error recovers.

\* **`bayes_ref`'s temperature is unclassed (`ice_score.py` labels it "unclassed (lid R)" since 5 Dec; the first scoring printed "class breaks").** Its refit relearns the power prior but keeps the
case sets' response matrix `R`, which in every arm is G109's lid-cooled PACT response (checked: `R` identical to G109's
in all five `ice/*.npz`). Under the plate it therefore maps a correct power estimate (`pow_rel` 0.061) through the
wrong cooling model, giving 7 K. A fair refit needs the plate's own `R` (900 bin responses solved in 3D-ICE, several
hours) and, for `kT_leak`, `R` relinearised at the operating point. Not run.

Predictions: F69b "no effect or mismatch": right for the data-driven estimators. F70: `field_model` "no effect" wrong
(mismatch); `ridge_map` "mismatch" right.
