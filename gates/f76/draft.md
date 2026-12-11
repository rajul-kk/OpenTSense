# F76 draft (task f76-leak-mismatch, RQ3 model mismatch): leakage feedback the estimators do not model

Written 7 Dec 2026. Status: dry runs on the cal split done; bar approved by the student.

## Question

S3 (G95) measured how close each kit sits to thermal runaway; G84's truth leaves leakage feedback out. F76 asks:
**does buried-die recovery degrade when the truth includes the leakage-temperature loop but the estimators were
fitted without it, and does the loss grow as the runaway safety factor 1/f shrinks?**

## The change

G84's pilot (`gates/g84/runs/main/host/cases.npz`) with the loop folded into the truth (`gates/f76/build.py`):
T = T_lin + Rb @ P_leak(T_amb + T_block), solved per case by fixed-point iteration on the block cells. P_leak per
die is G92e's Ibex leakage/dynamic ratio for a kit (`dry/leak_ratio.py` -> `record/leak_ratio.json`, log-linear in
T over 25-125 C) times G71's block budget, spread evenly over the 1 mm block, scaled by s. T_amb = 300 K. Readings
keep G84's noise draws; P gains the binned leakage.

| Arm | Fit on | Scored on |
|---|---|---|
| linear | G84 train | G84 cal/test |
| matched | the loop's train cases | the loop's cal/test cases |
| mismatch | G84's linear train cases (`score_arms.hybrid`) | the loop's cal/test cases |

Scale: s* = 9.199 for ASAP7 LVT on G84's hottest case (bisection, rtol 1e-4); arms at f = s / s* = 0.25, 0.5, 0.75,
0.9; plus each kit at s = 1 (IHP, ASAP7 RVT, ASAP7 LVT).

## Dry runs (cal split; `runs/dry/loop.json`, `record/dry_score_cal.json`)

| Arm | rho max | Buried extra rise max (K) | Field model buried RMSE (K), mismatch | matched | Bayes buried power error, mismatch | matched |
|---|---|---|---|---|---|---|
| linear | 0 | 0 | 0.083 | - | 0.351 | - |
| f = 0.25 | 0.11 | 2.9 | 0.082 | 0.083 | 0.366 | 0.357 |
| f = 0.5 | 0.24 | 6.7 | 0.089 | 0.083 | 0.384 | 0.369 |
| f = 0.75 | 0.42 | 12.1 | 0.108 | 0.082 | 0.408 | 0.376 |
| f = 0.9 | 0.61 | 17.5 | 0.132 | 0.083 | 0.430 | 0.364 |

At each kit's real leakage (s = 1) the change is under 0.001 K. Noise floor: `dry/noise_floor.py` redraws sensor
noise 10 times (`record/dry_noise_cal.json`); a null arm (linear vs linear) gives the ratio from noise alone.

## Bar (owner)

Test split, buried die, field model RMSE, mean of per-program medians:
PASS if mismatch / matched >= 1.25 at f = 0.9 **and** the ratio rises over f = 0.5, 0.75, 0.9. Prediction: PASS.

## Validity (INVALID, not FAIL)

Any case fails to converge; any arm's non-train rows differ between matched and mismatch; the linear arm's test
numbers differ from G84's record.

## Design checks

- Dry runs score cal only; the gated run scores test once.
- Imports by package (`gates.f76`).
- The loop is built on G84's own factorised operator and stored fields; non-feedback arrays are copied.
- S scales absolute leakage watts, not a factor through G84's normalisation.
- The noise floor uses the bar's mean-of-medians statistic.
- `score_arms` and `noise_floor` import `gates.f76.build`; shared parts move into the package later.
- JSON values converted with `float()`.

## Run plan

`score_arms.py gates/f76/runs/dry test f50 f75 f90` on the built case sets: scoring only, about 10 min.
Registration committed first.
