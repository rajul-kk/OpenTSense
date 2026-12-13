# F52 Registration: G110's estimators, trained at TT, scored on SS and FF corner chips

Written 27 Nov 2026, after the dry run (`draft.md`, `dry/summary-v2.json`, `dry/slack-v2/`) and before any corner
case set is scored. Bars: proposed in the dry report and approved by the owner on 27 Nov 2026 ("do your bars go
ahead"). The estimators the bar names (ridge_map, field_model) are fixed here, before any test score.

## 1. Sealing and single pass

- G84's pinned split (sha `7cfeaae4...`); its test programs were scored once by G110. F52 adds no estimator,
  hyperparameter or threshold chosen on test: G110's frozen `average`, `field_model`, `bayes_ref`, `ridge_map`, fit
  on train and scored on test exactly as `gates/g110/run.py` `_score_seen`.
- One run, after this file, `run.py` and its test are queued. A failed control is reported, not re-run.

## 2. Construction

A corner is a uniform scale on the Ibex die's power (dry step 1: 4 x 4 region cosine to TT 0.99999, region ratio
spread 2-4%, over 2 train programs x 2 windows). Each variant scales the **test programs' dyn_W only** in a copy of
G109's TT `result.json` (sha `4f1978cb...12949c`). So G84's train-median normaliser and every train/cal case stay at
TT: the estimators are trained and calibrated on TT chips and scored on corner chips. Declared: the corner applies
to the CPU block only; the TPU maps, the dark background and S2's other tiers stay at TT.

| Variant | Factor | Source |
|---|---|---|
| TT | 1.0 | control |
| FF | 1.304 | dry total FF/TT (`dry/summary-v2.json`), meets timing (+186 ps) |
| SS | 0.789 | dry total SS/TT at the TT clock (declared non-physical: SS misses timing by 658 ps) |
| SS_slow | 0.537 | 0.7892 x 1,400 / 2,058.2 ps (unrounded SS/TT; period = 1,400 + 658.2 ps, SS's worst path, `dry/slack-v2/`) |

## 3. Statistic and bar

Statistic: G110's mean over the 4 test groups of each group's median error, primary die (g71 `bot`, S2 `base`).

**PASS** if all hold:
1. Control: every variant's train and cal rows (T and P) are identical to the TT set's; the TT set's test scores
   equal G110's record (`primary.{g71,s2}_ideal`) within 1e-6 for all four estimators, peak and power error.
   (Dry, on cal: the rebuilt and G109's sets score within 2.7e-15.)
2. For `ridge_map` and `field_model`, on g71 and S2, for FF, SS and SS_slow: peak error <= 1.5 x the same
   estimator's TT peak error (12 checks).

**FAIL** if a control fails or any of the 12 checks fails. Reported, not gated: power error (`pow_rel`, which unlike
the error in K does not move with the power scale on its own), `bayes_ref`, `average`.

Dry prediction: the estimators calibrate a power level on TT chips, so a uniform scale shows up as a level error on
the test chips roughly proportional to |k - 1| of the CPU block's temperature rise. FF (+30%) is the likeliest
failure; SS_slow (-46%) could fail too. Not predicted numerically.

## 4. Command (once, medium memory slot, logged)

`python gates/f52/run.py gates/f52/runs/gated` (8 case-set builds, 8 scoring units).
Record: `record/gated/result.json` and `manifest.json`; README with the verdict table.

Builder and corner files: `gates/g84/make_cases.py` sha `58693990...97582` (edited since G109's build; rebuilds agree
with G109's sets to 5e-14 K in `readings`, T and P identical, cal scores to 2.7e-15: `../f50/dry/builder_check-v1.json`,
`../f50/dry/control_cal-v1.json`). The corner factors come from `dry/power-v2/` and `dry/slack-v2/`, rerun with one
Liberty file per cell family (v1 also loaded FF's newer SIMPLE library; v2's totals, ratios and slacks are identical
to v1's). The train/cal identity check compares T and P only, which is what every variant shares by construction;
`readings` carry the build's 5e-14 noise. `run.py` checks the two pinned hashes before building.

Design checks: TT source hash; train/cal identity and G110 control, same split; normaliser from TT
train only, G110's scorer unchanged; builder as above, resumes per unit, factors fixed above
from dry files, thresholds fixed here.

_Wording edited on 10 Dec 2026 to drop internal process notes; bars, rules, seeds and pins unchanged._
