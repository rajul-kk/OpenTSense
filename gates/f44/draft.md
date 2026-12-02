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

## Proposed bars (owner to fix)

- **Primary:** the buried-die `pow_rel` of `bayes_ref` and `ridge_map` rises from `r13` to `r0p3`: the
  group-bootstrap 95% CI of `r0p3 − r13` excludes 0 and `|diff| ≥ 3 × max(floor_sd, noise-redraw SD if run)`.
  The trend over the 6 thick tiers is a Spearman against R'' (≤ −0.8 proposed), not strict monotonicity. The
  low-R'' tiers have nearly saturated (buried peak rise 55.07 K at `r1p2` and 55.13 K at `r0p3`, `runs/op-*/meta.json`),
  so adjacent tiers there may swap order by noise.
- **Secondary:** the G110 ranking (`ridge_map` ties `field_model` on peak; `ridge_map` beats `bayes_ref` on power)
  is reported per tier, not gated.
- **DFS:** Spearman ≤ −0.8 between DFS and buried `pow_rel` over the 6 tiers, reported with its permutation p.
- **Thin control:** `|r1p2 − r1p2_thin|` is reported. If it exceeds 3 × floor, the lateral spreading of the thick
  high-k bond is a confound, and the R'' curve is restated as an upper bound.

## Lints checked

- **A2:** `r13` must reproduce G109's gated g71 sha (`runs/cases/r13.tier.json`). Every other tier's split,
  sensors, train groups and train `P` must equal `r13`'s before scoring, and each case json names its tier operator
  (`build.record_tier_inputs`).
- **A4:** tiers share cases, sites and noise draws, so every contrast is like with like. Only the operator changes,
  and the thin control isolates bond thickness.
- **A9:** one tier table (`capture_bond.TIERS`); `build.py` imports it.
- **A10:** cost is measured on `r13` before the other tiers.
- **A14:** outputs go under `runs/` per tier, and reruns get new names.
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
