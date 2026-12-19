# F48 registration: cross-corner sensors (19 Dec 2026)

Registered 19 Dec 2026 before scoring the test split (bars approved by the owner, D29).

## Question

G109 and G110 trained and scored learned maps on the same sensor chip and process corner (in-place calibration).
Does the learned advantage over `field_model` survive on an unseen process corner (`loco`), and how much RMSE does
leaving out a corner cost relative to in-place calibration (`matched`)?

## Setup

- **Parent:** `gates/g109/runs/gated/g71.npz` (verified against G110 content pin `PINNED_SHAS[PARENT]`).
- **Split:** `train` (240 rows) for fitting, `test` for scoring (never scored cross-corner before; G110 scored these
  fields under in-place calibration only).
- **Profiles:** `ihp_ring` (primary, gated) and `asap7_ring` (secondary, reported only).
- **Seed:** one registered seed (`seed = 48`, distinct from dry seeds `0, 1, 2`).
- **Estimators:** G110 sweep set (`SWEEP_ESTS`: `average`, `field_model`, `bayes_power`, `bayes_lw`, `bayes_ref`,
  `ridge_map`, `mlp`).
- **Arms:** `matched`, `loco`, `loco_trim` (reported only), `single_<corner>` (reported only); told noise computed
  from each arm's own training rows only.
- **Statistic:** buried-die (`bot`) `rmse_K`, `mean_group_median`, tag `all`.

## Pass bars (per corner, never averaged; primary profile `ihp_ring`)

1. **Bar 1 (Primary — learned advantage survives an unseen corner):**
   `loco best learned - loco field_model < 0` on **`ss`** and **`ff`** (`tt` reported only, not gated; at `tt`,
   `ihp_ring` has zero corner error and the dry gap `+0.011 ± 0.076 K` lies inside noise).
2. **Bar 2 (Secondary — cross-corner cost vs. in-place calibration):**
   `loco best learned - matched best learned <= 0.25 K` on each of **`tt`**, **`ss`**, and **`ff`** separately
   (`ff` is predicted to FAIL on extrapolation; dry mean `+0.784 ± 0.024 K`).

Overall Bar 1 verdict is PASS iff both `ss` and `ff` pass Bar 1; Bar 2 is reported per corner (`tt`, `ss`, `ff`).

## Invalidation rules

Run is **INVALID** if the parent SHA-256 differs from `PINNED_SHAS[PARENT]`, any scored cell is missing, or any
scored RMSE is non-finite.
