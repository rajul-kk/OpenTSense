# F44 (G85): Die coupling and bond resistance (RQ3), draft

Written 24 Nov 2026. Status: **DRAFT + dry run in progress**. The bars below are proposals; the owner fixes them
before registration. No estimator is fitted on or scored against a `test` split. One disclosure: the first
`floor-v1` launch checked that tiers share cases by comparing the whole `P` arrays, test rows included (equality only,
no score). The check now uses train rows (`dry_floor.py`), and the summary is regenerated with it.

## Question

As the bond between the dies gets thinner thermally (micro-bump about 10 mm²K/W, down to hybrid about 1.2 and
monolithic-like about 0.3), how do buried-die temperature and power recovery change? Is the change the one the
degrees of freedom for signal (DFS) predict, and does the ranking of estimators from G110 hold across bond tiers?

Expectation (stated before any number): a thinner bond couples the dies more tightly. Both dies carry 8 sensors, so
each die's sensors see more of the other die's heat as R'' falls. The two dies' responses become more alike, so the
buried die's power becomes harder to separate from the top die's: buried power error should rise as R'' falls. The
buried die's peak temperature is smoothed by the stronger coupling (the captured peaks converge, `runs/op-*/meta.json`),
so peak error is expected to change less. With no buried sensors (control `nobur8`), a thinner bond should help the
buried peak, since then the top die's sensors are its only view. The DFS per die should track the power error (G73).

## Design

- **Stack:** the G71 3D stack (two 3 × 3 mm dies, buried `bot`), the one with a captured PACT operator and G109
  case set. Only the bond layer changes: `k = t / R''` at t = 20 µm.
- **Tiers (R'' in mm²K/W):**
  - `r13`: 13.3, G71 as built (k = 1.5).
  - `r10`: 10, micro-bump.
  - `r5`: 5.
  - `r2p5`: 2.5.
  - `r1p2`: 1.2, hybrid.
  - `r0p3`: 0.3, monolithic-like.
  - Control `r1p2_thin`: 1.2 at t = 2 µm.
- **Cases:** G84's builder runs unchanged per tier (`build.py`), with the same programs, TPU draws, pinned split,
  sensor sites and noise draws as G109's gated `g71.npz`. Only the operator differs, so contrasts across tiers are
  paired case by case.
- **Estimators:** G110's core set (`average`, `field_model`, `bayes_power`, `bayes_ref`, `ridge_map`), fitted per
  tier on train.
- **Metrics:** buried `bot` `peak_err_K` and `pow_rel`, and the same on `top`; DFS per die from each tier's `R` and
  the train prior.

## Dry run (train only)

1. **Operators** (`capture_bond.py`, Docker, heavy slot): one PACT capture per tier. Parity is measured per tier
   (`meta.json` `parity_max_dT_K`: PACT's own steady maps vs the builder's solve at the same power). Time and peak
   are recorded (A10).
2. **Control 1 (A15):** `r13` rebuilt through `build.py` must give G109's gated g71 sha256 (`ad8dcd19…`).
3. **Floor:** grouped 5-fold CV inside train, fold seeds 0–2, per tier, as `gates/g110/dry/floor.py`. The floor SD
   is the SD over 3 fold seeds of the paired `tier − r13` contrast. Both tiers share folds, programs and the noise
   draw, so this floor covers fold assignment only and can be near 0. The gate therefore also uses the group
   bootstrap over train programs (`ci95`) and reports `between_program_sd`. A noise-redraw floor (cases rebuilt with a
   second noise seed) is an option for the owner, at about 1 min per tier build plus the CV.
4. **Control 2:** the 0-buried-sensor layout (`nobur8` sites) at `r1p2` must miss the peak bar on `bot`, which
   shows the bar can fail.
5. **DFS check:** Spearman between the per-tier DFS and the per-tier error, over the 6 R'' tiers.

## Dry results (train only, 24 Nov)

Tracked copies of `summary.json` and `nobur.json`: `record/2026-11-24_dry_v1/` (same sha256).

Sources: `runs/floor-v1/summary.json` (sha256 `634d5496…`, 12 train programs, 3 fold seeds, written by
`dry_floor.py` run with `python -W error`, rc=0 in `runs/floor-v1-summary3.log`; the flag is recorded in the launch
line, not the log), `runs/cases/r13.tier.json`, `runs/floor-v1.log`.

- **Control 1 (A15):** `r13` rebuilt gives case sha `ad8dcd19…`, G109's gated g71 set (`r13.tier.json`).
- **Cost (A10):** 21 units (7 tiers × 3 seeds), 193–565 s each, 5,377 s in total (`floor-v1.log`). Low-R'' tiers
  run faster (about 195 s) than `r13`/`r10` (291–565 s); the cause is unverified.
- **Buried `pow_rel` per tier** (mean over groups and seeds):

  | estimator | r13 | r10 | r5 | r2p5 | r1p2 | r0p3 | r1p2_thin |
  |---|---|---|---|---|---|---|---|
  | `bayes_ref` | 0.130 | 0.137 | 0.152 | 0.163 | 0.186 | 0.253 | 0.186 |
  | `ridge_map` | 0.122 | 0.131 | 0.146 | 0.156 | 0.171 | 0.195 | 0.171 |
  | `bayes_power` | 0.379 | 0.401 | 0.456 | 0.556 | 0.790 | 1.401 | 0.787 |
  | `average` | 0.256 | 0.256 | 0.256 | 0.256 | 0.256 | 0.256 | 0.256 |

  `average`'s power prediction ignores the operator, so it is constant on every tier and has no trend
  (`trend_spearman_vs_R_constant`, `dfs_vs_error_spearman_constant`), so both Spearman sections leave it out.
- **Primary contrast `r0p3 − r13`, buried `pow_rel`:**

  | estimator | diff | floor_sd | between_program_sd | ci95 |
  |---|---|---|---|---|
  | `bayes_ref` | +0.124 | 0.0027 | 0.066 | [+0.090, +0.161] |
  | `ridge_map` | +0.072 | 0.0047 | 0.080 | [+0.044, +0.121] |

  Both clear the proposed primary bar: the CI excludes 0 and the diff is at least 3 × floor_sd (0.008 and 0.014).
  Every thick tier's contrast with `r13` has a CI above 0 for both estimators, `r10` included (+0.008 / +0.009).
- **Floor vs spread (L96):** for the two gated keys (`bayes_ref` and `ridge_map` buried `pow_rel`), the
  fold-seed floor_sd is 0.0006–0.0062 across all tier contrasts, while between_program_sd is 0.011–0.080. As the
  design says, the fold-only floor is far below the program-to-program spread, so the group bootstrap, not
  floor_sd, is the binding uncertainty.
- **Trend over the 6 thick tiers:** the Spearman of buried `pow_rel` against R'' is −1.0 for `bayes_ref`,
  `ridge_map` and `bayes_power`. The tiers are one deterministic sweep over the same programs, sites and noise
  draw, not independent samples, so no permutation p is claimed. 1/6! = 1/720 is only the chance that a random
  order would be perfectly ranked.
- **DFS:** buried-die DFS falls from 2.60 (`r13`) to 1.81 (`r0p3`); top-die DFS stays between 1.56 and 1.75. The
  Spearman of DFS against buried `pow_rel` is −1.0 for all three power estimators. On the top die it is −0.94
  (`bayes_power`), −0.54 (`bayes_ref`) and −0.49 (`ridge_map`).
- **Buried peak error depends on the estimator:**
  - `ridge_map` falls from 0.184 to 0.095 K (`r0p3 − r13` = −0.090 K, ci95 [−0.181, −0.029], ρ vs R'' = +0.94).
  - `field_model` falls from 0.178 to 0.123 K (ci95 [−0.078, −0.034]), but not monotonically (ρ = +0.49).
  - `bayes_ref` rises from 2.04 to 2.51 K (+0.476 K, ci95 [+0.406, +0.555], ρ = −0.83).
  - `average` rises from 4.90 to 5.95 K (ρ = −1.0).

  So stronger coupling does not make the buried peak easier to recover in general: it helps the field estimators
  and hurts `bayes_ref` and `average`. On the top die, the four sensor-based estimators drop monotonically
  (`ridge_map` 0.310 → 0.072 K) and `average` rises (5.77 → 6.02 K).
- **Thin control:** `r1p2` and `r1p2_thin` differ by at most 0.0002 in buried `pow_rel` for `bayes_ref`/`ridge_map`
  (0.1865 vs 0.1864, 0.1710 vs 0.1708). There are two limits:
  - `summary.json` has no paired `r1p2 − r1p2_thin` floor. The only comparison is with 3 × floor_sd of
    `r1p2 − r13` (≥ 0.014), a proxy.
  - Only `r1p2` (k = 16.7 W/m·K) has a thin twin, not `r0p3` (k = 66.7), where the largest jump is. Lateral
    spreading at `r0p3` is untested.

  At `r1p2`, `field_model`'s buried peak still shifts by 0.0135 K between thick and thin, 24% of its
  `r0p3 − r13` change.
- **Control 2 (`nobur8`, no buried sensors, fold seed 0)**, buried `peak_err_K` (`runs/nobur-v1/nobur.json`,
  sha256 `eeb02f53…`, LF; the CRLF first write was `dd12e577…`, same content; with-sensor values from `summary.json`):

  | estimator | r13 nobur8 | r1p2 nobur8 | r0p3 nobur8 | `r0p3 − r13` (ci95) | r0p3 with buried sensors |
  |---|---|---|---|---|---|
  | `ridge_map` | 0.543 | 0.288 | 0.130 | −0.413 [−0.736, −0.221] | 0.095 |
  | `field_model` | 0.561 | 0.275 | 0.142 | −0.419 [−0.747, −0.226] | 0.123 |
  | `bayes_power` | 6.950 | 0.469 | 0.392 | −6.559 [−7.173, −5.751] | 0.298 |
  | `bayes_ref` | 2.506 | 2.562 | 2.531 | +0.025 [−0.335, +0.296] | 2.514 |
  | `average` | 4.896 | 5.904 | 5.956 | +1.060 [+0.486, +1.481] | 5.947 |

  Without buried sensors, a thinner bond helps the buried peak of the field estimators, as the expectation stated
  before the run. At `r13` their error is about 3 × the with-sensor value (0.543 vs 0.184 K for `ridge_map`). By
  `r0p3` the gap is 0.035 K. That gap is not a paired contrast: the with-sensor column is a 3-seed mean on the
  original case set, while `nobur8` is fold seed 0 on a variant with its own noise seed. The design says this
  control "must miss the peak bar", but the proposed bars set no peak bar, so the pass/fail form of Control 2 is
  open for the owner (see below). This control uses one fold seed and has no floor of its own.
  `bayes_power` at `r13` without buried sensors (6.95 K) is worse than `average` (4.90 K). The cause is
  unverified and not diagnosed.

## Proposed bars (owner to fix)

- **Primary:** the buried-die `pow_rel` of `bayes_ref` and `ridge_map` rises from `r13` to `r0p3`: the
  group-bootstrap 95% CI of `r0p3 − r13` excludes 0 and `|diff| ≥ 3 × max(floor_sd, noise-redraw SD if run)`.
  The trend over the 6 thick tiers is a Spearman against R'' (≤ −0.8 proposed), not strict monotonicity. The
  low-R'' tiers have nearly saturated (buried peak rise 55.07 K at `r1p2` and 55.13 K at `r0p3`, `runs/op-*/meta.json`),
  so adjacent tiers there may swap order by noise.
- **Secondary:** the G110 ranking (`ridge_map` ties `field_model` on peak; `ridge_map` beats `bayes_ref` on power)
  is reported per tier, not gated.
- **DFS:** Spearman ≤ −0.8 between DFS and buried `pow_rel` over the 6 tiers (no p: the tiers are one paired sweep, not independent samples).
- **Thin control:** `|r1p2 − r1p2_thin|` is reported. If it exceeds 3 × floor, the lateral spreading of the thick
  high-k bond is a confound, and the R'' curve is restated as an upper bound.
- **Open for the owner after the dry run:**
  1. Control 2 needs a pass/fail form. One option: `nobur8` at `r13` must miss a buried peak bar that the
     with-sensor layout meets. The dry run gives `ridge_map` 0.543 K without buried sensors vs 0.184 K with them.
  2. A paired `r1p2 − r1p2_thin` floor, and a thin twin at `r0p3`, if the thin control is to be gated.
  3. Whether to add the noise-redraw floor, since the fold floor is near zero (L96).
  4. The buried DFS bar cannot fail on its own. Buried DFS and buried `pow_rel` are both monotone in R'', so
     ρ = −1.0 follows from the primary trend. The top die is the only independent test, and there `bayes_ref`
     (−0.54) and `ridge_map` (−0.49) would miss ≤ −0.8. Should the DFS bar be on the top die, both dies, or
     reported only?

## Owner decisions (24 Nov 2026, 15:25, "do recommended")

1. Control 2 is gated on `ridge_map`'s buried peak error: `r13_nobur8` `> 0.30 K` while `r13` with buried sensors
   `< 0.25 K`. The decision did not say which verdict a Control 2 failure gives; asked separately, the owner
   chose INCONCLUSIVE (25 Nov, also for open3d G4b's `zlow`).
2. The thin control gets a paired `thick − thin` floor and a second twin, `r0p3_thin` (t = 2 µm, R'' = 0.3; captured
   36 s, parity 0.005 K, case `24d9bba2…`). The floors come from `floor-v2` (`dry_floor.py` `thin_pairs`).
3. No noise-redraw floor. The group-bootstrap 95% CI is binding; the fold-only floor is disclosed.
4. DFS is reported only.

The bars as registered are in [registration.md](registration.md).

## Lints checked

- **A2:** `r13` must reproduce G109's gated g71 sha (`runs/cases/r13.tier.json`). Every other tier's split,
  sensors, train groups and train `P` must equal `r13`'s before scoring, and each case json names its tier operator
  (`build.record_tier_inputs`).
- **A4:** tiers share cases and sites (checked: `dry_floor.load_paired`, also used by `dry_nobur.py`), and the noise
  draw by construction (`build.py` reuses G84's seeds; not checked by the scorer). Every contrast is like with like:
  only the operator changes, and the thin control isolates bond thickness.
- **A9:** one tier table (`capture_bond.TIERS`); `build.py` imports it.
- **A10:** cost is measured on `r13` before the other tiers.
- **A14:** outputs go under `runs/` per tier, and reruns get new names. One exception: `floor-v1/summary.json` was
  regenerated in place twice from the same 21 units (summary-code fixes). The first code's output is kept as
  `runs/floor-v1/summary.v0.json`, and the intermediate `b12eb283…` is gone. Against v0, the scores agree to a
  relative 4e-16, `diff` to 2e-13, and `floor_sd` is identical. `between_program_sd` differs (up to 0.80 relative)
  because v0 used an earlier definition; the current one is the SD over programs of the seed-averaged per-group
  difference.
- **A17 (24 Nov fix):** new CV units store the case sha that made them, and reuse refuses a missing or different
  pin (`dry_floor.cv_unit`). The v1 units predate the pin, so the current code refuses `runs/floor-v1` and
  `runs/nobur-v1`. A check on pinned scratch copies gave `summary.json` byte-identical (`634d5496…`) and
  `nobur.json` tiers equal.
- **A15:** `r13` must reproduce G109's sha.
- **A16/A17:** one unit per tier, skipped if `meta.json` exists, with the end marker written last.
- **A21:** PACT is the only solver here. Cross-solver checks are G87's.
- **A25:** README numbers cite `runs/` and `record/` files.
- Code lints:
  - **L91:** the swap is done in `build.py`, and the pinned `make_cases.py` is left untouched.
  - **L93/L94:** the gated runner will pin every tier's case sha, and compute `complete` from the units.

## Caveats

- PACT has no anisotropic conductivity. The thick high-k bond also spreads heat sideways; the `r1p2_thin` control
  measures how much.
- There is one stack (G71). The S2/S4 G93 stacks have their own bond tables and would need their own captures.
