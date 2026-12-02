# G110: learned vs classical estimators on the benchmark v2 sets (DRAFT, 23 Nov 2026)

Plan rank 1b (`../../../gates-plan.md`, row 1). G110 asks one question on G109's frozen sets: when do learned
estimators (ridge regression, a small MLP) beat classical cross-die Bayes (sample-covariance and Ledoit-Wolf power
priors, the PCA field model, a training-free Matérn prior)? That covers a seen stack, and a stack the learners never
trained on. Design choices are made under the owner's 23 Nov delegation ("do the rest and finsh the task graph
without me having to prompt you"), each logged as a dated decisions row.

## Sealing (the rule every dry step follows)

- S4 is 0/0/400 test, so **any** estimator run on S4 is the sealed test. The g71 and S2 test splits are sealed too.
- The dry work uses only g71 and S2 train/cal indices. `dry/` scripts pass index arrays explicitly and assert
  `"test" not in split[idx]`. They never open `runs/gated/s4.npz` (a test opens the script source and checks this).
- The sealed test runs **once**, after G109's amendments (task `g109-amend`: cva6, D6 layouts, G106 sensor
  profiles). Scoring the ideal-sensor sets now and the realistic ones later would be two looks at the same test
  fields. So the registered sets are the amended ones, by sha, with realistic sensors as the plan row asks.

## What 4 test groups can show (checked 23 Nov)

G84's pin has 4 test programs. `metrics.bootstrap_diff` on 4 groups returns p = 0 whenever the four group
differences share a sign ([1, 2, 3, 4] gives p = 0; [1, 2, 3, -0.5] gives p = 0.033; [1, 1, 1, -3] gives p = 1).
That p measures sign agreement, not size, so Holm on it cannot carry a verdict. **Bar form (as G79):**
- the effect must be at least k × the dry floor;
- the group-bootstrap lower 95% bound must be above 0;
- Holm p over the family is reported, not gated.
On S4 all 20 programs are test, so the unseen-stack contrast has 20 groups.

## Estimators

| Name | Kind | Fit on train | Tuned by | New code |
|---|---|---|---|---|
| `average` | floor | mean T, P | none | exists |
| `field_model` | classical, PCA prior on T | `GaussianField`, energy 0.9999 | frozen at G84's value | exists |
| `bayes_power` | classical, power prior | sample covariance + 1e-3 trace shrink | frozen at G84's value | exists |
| `bayes_lw` | classical, power prior | Ledoit-Wolf covariance | none (analytic shrink) | `bayes_power` with another covariance |
| `bayes_ref` | classical, power prior | as `bayes_power`, updated about the training mean readings (G77's `reference="readings"`) | frozen as `bayes_power` | `posterior_power` about ȳ |
| `matern` | classical, **training-free** | Matérn 3/2 kernel on bin centres, per die, variance from nominal die power | length scale from a fixed grid by grouped CV on g71/S2; frozen for S4 | dense kernel, no SPDE |
| `ridge_map` | learned, linear | multi-output ridge, readings → [T, P] (SVD solve) | α ∈ 10^-9..10^4 by grouped 5-fold CV inside train | numpy |
| `mlp` | learned, nonlinear | 2 hidden layers, readings → [T, P] (PCA of the weighted targets, one common scale) | width {64, 256} × weight decay {1e-4, 1e-2}, fixed now; 3 seeds | sklearn `MLPRegressor` |

- **Grid fixed in advance:** the grids above are fixed before any cal number exists.
- **Where:** `opentsense/bench/learned.py`, not `bench/estimators.py`, whose sha G104/G107/G108 pin. sklearn is
  imported inside `fit`.
- **Incumbents:** `field_model` and `bayes_power` keep G84's settings, so G84-G108 stay comparable. Tuning only the
  learners is a stated asymmetry in the learners' favour.
- **Check (narrowed after review S #4):** `ridge_map` and `field_model` are both affine in the readings
  with priors learned from the same training fields, so they can coincide. The dry run measures this in train CV; if
  they coincide (median per-case peak difference under 0.01 K) that pair leaves the comparison family.
  `bayes_power`/`bayes_lw` cannot coincide with them: they map power to temperature through the 10 × 10 bin operator
  R, whose fixed error at the sensors is up to 2.0 K on g71 (0.56 K on S2, measured on `dry/tt_*` train).
  `bayes_ref` removes that error from the power update, not from T = R·P. So "learned beats Bayes" on temperature
  is partly "the field is not binned", and the write-up must say so.

## Unseen-stack contract (S4; developed on g71 ↔ S2, never on S4)

- **Scoring:** `score()` refuses a set with no train cases (`score.py:50-52`), so `gates/g110/` gets a zero-train
  scorer. It calls `predict`, `metrics.per_case` and the same summaries, and passes the stack metadata below
  explicitly (`cases.Public` carries readings, sensors, noise, R and shapes only). It is tested on a zero-train view of
  S2 and a synthetic S4-shaped stack before the sealed run.
- **Units:**
  - Matérn bin centres are in die fractions [0, 1]², not mm. S4's cells are 500 × 514 µm and its 15 rows split
    into 2- and 1-cell bins.
  - The carried S2 prior moves as power density: divide by S2's bin areas, resample, multiply by S4's.
- **Public inputs on the unseen stack:**
  - R, the sensor sites, noise σ, die names and buried flags;
  - nominal per-die power from the stack config (`gates/g93/stacks.py`, the totals G109 scaled to).
  - No training fields or power maps.
- **Learners:** `ridge_map` and `mlp` map readings of one stack's size to fields of that stack's size (16 → 2×60×60 on
  g71, 72 → 9×22×22 on S2). They are **not applicable** to S4. That is the registered expected outcome, and a
  result about learned estimators in itself.
- **Floor:** `nominal`, R applied to uniform nominal power per die (replaces `average`, which needs training cases).
- **Classical:**
  - `matern` with the length scale chosen on g71/S2;
  - Tikhonov GCV about the nominal mean (`ridge_gcv` with μ = nominal);
  - `bayes_power` / `bayes_lw` with the prior carried over per die as a normalised spatial covariance from S2's
    `base` (the Ibex die), resampled to S4's `mid` bins and scaled to nominal power. Dies without a source die get
    `matern`.
- **Pseudo-unseen dry:** fit on g71 train and predict S2 train/cal, and the reverse. The contract is fixed there.
  Code: `gates/g110/unseen.py`, `bench/learned.py` `FixedPrior`/`FixedTikhonov`.

### Pseudo-unseen dry (24 Nov; target train/cal only)

`dry/unseen-v2.json`. Values are mean over groups of the group median, primary die: peak K / `pow_rel`. Matérn ℓ
from the fixed grid (0.05-0.8) picked on target **train** only: **ℓ = 0.2** (both v1 and v2).

| Direction | nominal | matern_l0.2 | tikhonov_nominal | bayes_carried | bayes_lw_carried |
|---|---|---|---|---|---|
| g71 → S2 `base`, train | 7.59 / 0.642 | 1.46 / 0.371 | 2.41 / 0.540 | 0.94 / 0.620 | 1.95 / 0.533 |
| g71 → S2 `base`, cal | 7.01 / 0.582 | 1.40 / 0.361 | 2.76 / 0.500 | 0.37 / 0.563 | 1.92 / 0.490 |
| S2 → g71 `bot`, train | 4.54 / 0.510 | 0.28 / 0.401 | 0.96 / 0.492 | 0.34 / 0.569 | 0.35 / 0.551 |
| S2 → g71 `bot`, cal | 4.41 / 0.452 | 0.37 / 0.390 | 0.78 / 0.471 | 0.40 / 0.571 | 0.41 / 0.553 |

- **v1 → v2:**
  - v1 took the nominal mean of the Ibex/TPU dies from their G93 floorplan maps. `make_cases` replaces those maps
    with Ibex/TPU power, so v1 put a 15× PHY strip (S2 base) or a 22× core/L3 contrast (S4 mid) into μ and C.
  - v2 spreads the floorplan's die total uniformly over the binned silicon. Power error drops on S2 for every
    estimator (nominal 1.11 → 0.64). Peak error rises (nominal 4.93 → 7.59 K): the strip had sat near the true peak
    by chance.
  - v1 is kept (`dry/unseen-v1.json`).
- **g71 → S2 carry:** 64 of g71 `bot`'s 100 bins are dark (constant 0.0045 W). Its covariance is
  zero there, so the carried prior pins most of S2 `base` to the nominal mean. S2 → S4 (full-die Ibex to full-die
  Ibex) does not have this. The g71 → S2 direction understates the carried prior, and the registration says so.
- **Reading (not a result):** on the held-back g71 die, the training-free Matérn prior is as good as the carried
  priors on peak (0.28 vs 0.34 K train), and better on power.
- **Population:** S4 all 20 programs (400 cases, 20 groups). Primary die `mid` (buried Ibex).

## Primary metrics and dies

- **Metrics:** buried-die peak error (K) and buried-die power error (`pow_rel`), per protocol §5 (decision 17, D8).
- **Dies:**
  - g71 `bot`;
  - S2 `base` only. The seven DRAM dies carry scaled nominal power, so they are reported per die but are not primary
    (G109 open item).
  - S4 `mid`.
- **Statistic:** as coded in `metrics.bootstrap_diff`: the mean over groups of each group's median, paired
  differences, 10,000 group resamples. The protocol's "median difference" wording stays open for the student, and the
  registration quotes the code.

## Comparison family (fixed at registration)

1. Best learned vs best classical on g71 `bot` and S2 `base`, both metrics. "Best" is chosen on train CV, never on
   cal or test.
2. `mlp` vs `ridge_map` (does nonlinearity help), same dies.
3. On S4: each applicable classical estimator vs `nominal`, and `bayes_power` with the S2 prior carried over vs
   `matern`.
4. D7 swapped-stack set (same programs, die powers swapped on g71): reported, not gated. It separates depth from
   power for G73's DFS ranking. It is built by `make_cases.py`, checked by G109's `check.py` and sha-pinned before
   anything scores it.

## Dry plan (cost first, A10)

1. **Time one MLP fold** on g71 and S2 (CPU, 4 threads) before booking anything. sklearn at 240 cases ×
   (2·3600 + 200) outputs is expected in seconds; Kaggle is not assumed.
2. **Floor:** grouped 5-fold CV inside train (12 programs, out-of-fold group differences), plus the MLP's 3-seed
   spread. The floor per contrast is the SD of the out-of-fold paired differences. k = 3 (plan rule, "bars ≥ 3×
   floor").
3. **Near-miss controls, shown to fail on cal:**
   - `ridge_map_a10000`: fixed α = 1e4, the grid's top ("chosen α × 1e4" could not fail, L92);
   - `bayes_power` with the prior of the wrong die (top and bottom swapped).
   Each must miss the bar on cal's 4 groups.
4. **Leak test** (all new estimators): set T and P outside `idx` to NaN before `fit`, and the predictions must be
   unchanged.
5. **Pseudo-unseen** g71 ↔ S2 as above, which fixes the carried-prior resampling and the Matérn length scale.

## Smoke, train → cal (23 Nov; nothing on test or S4)

All estimators were fitted on train and scored on cal's 4 groups. Values are the mean over groups of the group
median: buried-die peak error (K) / `pow_rel`. Code is `opentsense/bench/learned.py`, a separate module because
G104/G107/G108 pin `bench/estimators.py` by sha. `bayes_power` from it is byte-identical to the committed one on
both stacks (A15).

| Stack, die | average | field_model | bayes_power | bayes_lw | ridge_map | ridge_map_a10000 | mlp |
|---|---|---|---|---|---|---|---|
| g71 `bot` | 4.91 / 0.095 | 0.139 / – | 0.594 / 0.378 | 0.585 / 0.313 | 0.152 / 0.070 | 3.43 / 0.095 | 0.139 / 0.069 |
| S2 `base` | 1.30 / 0.093 | 0.260 / – | 0.953 / 0.049 | 0.951 / 0.049 | 0.270 / 0.037 | 1.11 / 0.088 | 0.220 / 0.039 |

`bayes_ref` (added after review S #4): g71 `bot` 2.13 K / 0.076, S2 `base` 0.388 K / 0.037. The power update no
longer reads the bin error as power (0.378 → 0.076 on g71). The temperature it implies, R·P, still carries the
error. MLP numbers are after Task S #2 (one common output scale instead of per-mode whitening). The first run, with
whitening, gave 0.159 and 0.212 K and took 42 s.

- **Cost (A10):**
  - MLP fit with its 4-config grid × 5 folds: 12 s on both stacks, CPU, under 0.1 GB Python heap;
  - `field_model` fit: 33 s, 1.3 GB.
  No Kaggle is needed.
- **Ridge:** CV picks α = 1e-9 on g71 (the grid's lower edge, the OLS limit with 16 readings and 240 cases) and
  α = 1 on S2.
- **Controls:**
  - The first control, "chosen α × 1e4", could not fail on g71 (0.153 vs 0.152 K), because the chosen α sits at
    the edge (L92).
  - The fixed `ridge_map_a10000` fails on both stacks (3.43 and 1.11 K).
- **Reading (not a result, 4 cal groups):** on peak error the learned maps tie `field_model` on g71 and the MLP
  leads on S2. On buried power both learned maps are far ahead of `bayes_power` on g71 (0.07 against 0.38), which
  repeats G84's finding that the power prior does worse than the average there. The floor and the bar come next.

## Floor (24 Nov; grouped 5-fold CV inside train, fold seeds 0-2, MLP seeds 0-2)

`runs/floor-v1/summary.json` (script `dry/floor.py`). Each train case gets one out-of-fold prediction per fold seed.
Score = mean over the 12 programs of the program median; floor = SD of a contrast over the reruns (3 fold seeds, × 3
MLP seeds where an MLP is in the pair).

| Out-of-fold, g71 `bot` / S2 `base` | peak K | `pow_rel` |
|---|---|---|
| `average` | 4.90 / 2.63 | 0.256 / 0.266 |
| `field_model` | **0.178 / 0.143** | – |
| `bayes_power` | 0.493 / 0.741 | 0.379 / 0.054 |
| `bayes_lw` | 0.480 / 0.753 | 0.315 / 0.053 |
| `bayes_ref` | 2.04 / 0.365 | 0.130 / **0.042** |
| `ridge_map` | 0.184 / 0.171 | **0.122 / 0.041** |
| `mlp` (mean of 3 seeds) | 0.475 / 0.464 | 0.187 / 0.081 |
| `ridge_map_a10000` (control) | 3.75 / 2.10 | 0.256 / 0.219 |

- **Best on train CV** (this run fixes the family's "best"):
  - learned: `ridge_map` on both metrics;
  - classical: `field_model` on peak, `bayes_ref` on power.
- **Contrasts** (effect, floor SD, between-program SD), g71 / S2:
  - `ridge_map − field_model`, peak: +0.006 / +0.028 K. The floor SD is 0.010 / 0.021 K. **Inside 3× floor on g71.**
    No coincidence by the 0.01 K rule: the median per-case peak difference is 0.059 / 0.078 K.
  - `ridge_map − bayes_ref`, power: −0.008 / −0.001. The floor SD is 0.0006 / 0.0005; the between-program SD is
    0.014 / 0.007.
  - `mlp − ridge_map`, peak: +0.29 / +0.29 K. The floor SD is 0.037 / 0.086 K. The MLP is worse beyond 3× floor on
    both stacks.
- **The MLP is unstable out of fold:**
  - out of fold (192 training cases): 0.47 K;
  - train → cal (240 cases): 0.14 K;
  - between-program SD: 0.53-0.58 K.
  The smoke's "MLP leads" was cal luck plus 25% more data.
- **What binds:** the floor SDs are 5-30× smaller than the between-program SDs. 3× floor is a low bar, so the
  group-bootstrap lower bound over 4 test groups decides every verdict.

## Near-miss controls on cal (24 Nov)

`dry/controls-v1.json` (script `dry/controls.py`). Fit on train, scored on cal's 4 groups. Control − reference, with the
group-bootstrap 95% interval:

| Control vs reference | g71 `bot` | S2 `base` |
|---|---|---|
| `ridge_map_a10000` vs `ridge_map`, peak K | +3.28 [+2.54, +3.77] | +0.84 [+0.22, +1.46] |
| `bayes_ref` with the wrong die's prior vs `bayes_ref`, `pow_rel` | +0.059 [+0.036, +0.083] | +0.056 [+0.021, +0.086] |
| the same, peak K | +0.058 [−0.000, +0.116] | +0.63 [+0.21, +0.92] |

- Both controls are worse beyond 3× floor, with the lower bound above 0, on their primary metric on both stacks, so
  the bar would refuse them.
- The exception is the wrong-die prior's peak error on g71, which does not separate. There, `bayes_ref`'s
  temperature is dominated by R's bin error (above), so peak error cannot tell its priors apart. Power is that
  estimator's primary metric.

## Proposed bars (for registration after `g109-amend`; decided under the owner's 23 Nov delegation)

The sealed run is train → test on the amended sets.

- **A contrast "holds"** when both are true:
  - |effect| ≥ 3 × its floor SD above;
  - the group-bootstrap 95% interval excludes 0.
- **"Ties"** when the effect is within 3× floor.
- **Otherwise inconclusive.** Holm p is reported, not gated.

| # | Contrast (primary die) | Predicted from the dry |
|---|---|---|
| 1a | `ridge_map` vs `field_model`, peak, g71 and S2 | tie on both (S2 +0.028 K against 3× floor 0.062 K) |
| 1b | `ridge_map` vs `bayes_ref`, `pow_rel`, g71 and S2 | tie |
| 2 | `mlp` (3-seed mean) vs `ridge_map`, peak, g71 and S2 | MLP worse, holds |
| 3a | S4 `mid`: `matern_l0.2`, `tikhonov_nominal`, `bayes_carried`, `bayes_lw_carried` each vs `nominal`, peak | each better, holds (pseudo-unseen: 4-16× lower) |
| 3b | S4 `mid`: `bayes_carried` (S2 `base` prior) vs `matern_l0.2`, peak and `pow_rel` | tie on peak; Matérn better on power (S2 → g71 dry) |

- **S4's estimators are training-free and deterministic,** so reruns have no spread and 3a/3b have no floor. Their
  bar is the interval alone, over 20 programs.
- A wrong prediction is reported as such. It is not a failure of the gate.

## What it does not claim

It makes no claim that a placement gain is an estimator gain (Track P stays G80). Programs are G84's 20 Embench-style
workloads on Ibex and the TPU. cva6 enters only through G109's amendment, as an `unseen-design` tag.

## Lints checked

- **A4:** one split source (G109's sets), the same masks for every estimator.
- **A5:** `case_id`/group kept to the bootstrap.
- **A6/A7:** the estimators go in `bench/learned.py`, the S4 contract and pairwise family in `gates/g110/`.
  `score()` and `_compare` are unchanged, because G102-G108 import them.
- **A9:** grids and the family are in one file (registration).
- **A10:** the MLP is timed first.
- **A14:** a new `runs/` with the record copied.
- **A15:** the incumbents' G84 numbers are reproduced on G84's set before any v2 number.
- **A22:** S4 bins are fixed by G109.
- **A25:** this draft cites the `bootstrap_diff` check.
- **L23:** sealing, and the leak test.
- **L57/L76:** margins from G110's own floor; controls shown to fail.
