# F45 (G87): wrong thermal model, and does calibrating it help? (DRAFT, 25 Nov 2026)

Plan rank 3 (`../../../gates-plan.md` rows 57, 86), RQ3 (model error). The exploratory gates found a wrong stack
model "costs little in temperature (0.61 / 0.94 K, G43), but matters for power recovery (G17)" (`findings.md:64`).
F45 asks this on the frozen v2 benchmark:

- **Cost:** how much does a wrong bond k / sink HTC cost the estimators?
- **Repair:** does calibrating the model from the real chip's own readings recover the accuracy, beyond the cheapest
  fix (re-centring on the chip's mean readings)?

## Framing (25 Nov)

- **Model error only exists sim-to-real.**
  - The estimators are fitted on *nominal simulation* (the stack as designed). They then read a *true world* whose
    bond or HTC differs.
  - Fitting on true-world fields would remove the model error by construction: `ridge_map` has no R at all, and
    `bayes_ref` centres on the training readings.
- **Calibration budget:** the true world's **cal split readings only**: 80 cases from 4 programs, with **no power and
  no fields**. This is what a bring-up lab has. Known-power calibration is owner question Q1.
- **Baselines a calibration must beat:**
  1. uncalibrated (nominal fit);
  2. **re-centred:** the nominal fit, with the readings shifted by (true cal mean − simulated train mean), which is
     G77's reference trick.
  A calibration that only beats (1) is not a result.
- **No inverse crime:**
  - The held-out true worlds sit **off** the calibration grid.
  - At least one held-out world differs in a direction the (bond, HTC) parameters cannot express: truth from
    another solver (3D-ICE vs PACT, G94: up to 0.4 K apart). That is owner question Q3.

## Dry probe (25 Nov; train/cal only, g71 `bot`, F44's bond tiers as worlds)

`dry/sim2real-v2.json` (script `dry/sim2real.py`). F44 built one G109-v2 g71 case set per bond tier
(`gates/f44/runs/cases/`): same programs, sensors and noise draws, only the operator differs. Estimators are fitted
on r13 train (G71 as built), and each world is scored on its own **train** split. Its cal split is the calibration
budget. **Grid calibration** picks the grid world whose simulated mean readings are closest to the true world's cal
mean, with the true world's own tier **left out** (always off-grid), then uses the estimators fitted in that world.

Peak K / `pow_rel`, mean over the 12 programs of the program median (nominal on itself, cal: `ridge_map` 0.15 / 0.070,
`field_model` 0.14 K, `bayes_ref` 2.13 / 0.076):

| World (R'' mm²K/W) | picked | `ridge_map` uncal → recentred → grid-cal | `field_model` peak uncal → grid-cal | `bayes_ref` `pow_rel` uncal → recentred → grid-cal |
|---|---|---|---|---|
| r10 | r13 | 0.24/0.211 → 0.17/0.090 → 0.24/0.211 | 0.64 → 0.64 | 0.224 → 0.114 → 0.224 |
| r5 | r2p5 | 0.25/0.567 → 0.78/0.156 → 0.12/0.399 | 1.18 → 0.26 | 0.581 → 0.187 → 0.461 |
| r2p5 | r1p2 | 0.27/0.782 → 1.52/0.199 → 0.11/0.338 | 1.36 → 0.16 | 0.806 → 0.235 → 0.389 |
| r1p2 | r0p3 | 0.32/0.897 → 1.90/0.228 → 0.16/0.199 | 1.42 → 0.17 | 0.924 → 0.264 → 0.232 |
| r0p3 | r1p2 | 0.27/0.873 → 1.57/0.242 → 0.09/0.188 | 1.47 → 0.10 | 0.897 → 0.276 → 0.233 |

- **The cost is real and is mostly power:**
  - A wrong bond multiplies buried-power error 3-13× (`ridge_map` 0.070 → 0.21-0.90).
  - `ridge_map`'s peak barely moves (0.15 → 0.24-0.32 K). `field_model`'s peak degrades up to 10× (0.14 → 1.47 K).
  - Against the power floor (~0.006, G110 floor-v1) this is 30-140× the floor. The question is not inside the noise.
- **Re-centring** repairs power (0.87 → 0.24) but **ruins the peak** at large perturbations (0.27 → 1.57 K). It moves
  every field by the mean shift.
- **Grid calibration** repairs the peak (to 0.09-0.17 K, `field_model` 1.47 → 0.10 K).
  - It repairs power only where the grid is fine near the world (r1p2, r0p3: 0.19-0.20, as good as an in-world fit
    on 80 cases).
  - Where the nearest grid world is 2× away in R'' (r5, r2p5), re-centring still wins on power (0.16 vs 0.40).
- **Grid + discrepancy re-centring** (`dry/sim2real-v3.json`; Kennedy–O'Hagan in its cheapest form: the parameter
  fit, then the readings shifted by what the picked world still leaves unexplained):

  | World | `ridge_map` grid-cal | grid + re-centre | re-centred only |
  |---|---|---|---|
  | r5 | **0.12** / 0.399 | 1.30 / 0.164 | 0.78 / **0.156** |
  | r2p5 | **0.11** / 0.338 | 0.97 / **0.154** | 1.52 / 0.199 |
  | r1p2 | **0.16** / 0.199 | 0.29 / **0.125** | 1.90 / 0.228 |
  | r0p3 | **0.09** / 0.188 | 0.91 / **0.164** | 1.57 / 0.242 |

  `bayes_ref` `pow_rel` with grid + re-centre: 0.167-0.208, best of its arms on r2p5-r0p3.
- **A trade-off, not one winner:**
  - The parameter fit fixes the peak.
  - Re-centring the residual gives the best power.
  - Any mean-shift re-centring damages the peak, because the shift moves the whole field.
- **The calibrated arm to register is per output:** temperature from the grid-calibrated model, power from the
  grid + re-centred readings. Both use only the cal readings, so no extra data is needed.
- **The r10 world picks nominal r13** (the nearest grid point): a mild error the calibration cannot see.
- **Cost:** 11.6 min per probe run, 1.3 GB.

## Design (provisional; owner questions below)

- **Worlds:**
  - Calibration grid: the bond tiers above × HTC {0.7, 1, 1.4} × nominal (Q2). That is new PACT captures (heavy,
    Docker, ~1 min each, F44's `capture_bond.py` pattern).
  - Held-out test worlds (new builds, their test split sealed until the run):
    - three off-grid (R'', HTC) points;
    - the cross-solver world (Q3).
  - F44's tiers were scored on test in F44's sealed run, so they are grid only, never F45 test worlds.
- **Arms:**
  - uncalibrated;
  - re-centred;
  - grid-calibrated;
  - grid + discrepancy re-centring;
  - **calibrated (registered):** T from grid-calibrated, P from grid + re-centring (see the dry).
  - A full GP discrepancy (Kennedy–O'Hagan proper) enters only if the dry shows the cheap form leaves a structured
    residual.
- **Estimators:**
  - `ridge_map` (primary: best learned on both metrics in F43);
  - `field_model` (peak);
  - `bayes_ref` (power).
- **Primary contrast:** best calibrated arm vs **re-centred**, per held-out world, on g71 `bot` `pow_rel` and peak.
- **Control** (L92, defined absolutely):
  - a calibration that picks the grid world **reflected** about nominal (as far on the other side);
  - it must fail on cal, and a control that does not fail makes the verdict INCONCLUSIVE (owner, 25 Nov).
- **Cost:**
  - one capture is about 1 min, so a 15-point grid plus 4 held-out worlds is about 20 heavy minutes;
  - one build is about 1 min;
  - the probe takes 11.6 min, mostly `field_model` fits, 1.3 GB.

## Owner questions (recommendation first)

1. **Calibration budget.** (a) The true world's cal readings only, no power (recommended: what a lab has). (b) Plus
   the metered total power per die on those cases.
2. **Parameters.** (a) Joint bond R'' × HTC grid, as the plan row says (recommended). (b) Bond only, reusing F44's
   tiers with no new captures.
3. **Cross-solver world.** (a) Include 3D-ICE truth as the held-out world the parameters cannot express
   (recommended). It needs 400 3D-ICE solves, or a basis proof (A15) if the truth is linear in a small power basis.
   (b) Defer to the write-up as a limitation.
4. **Bar.**
   - (a) Recommended: a calibrated arm holds against re-centred when its paired improvement is ≥ 3× the dry floor and
     the group-bootstrap 95% interval excludes 0. It is judged per held-out world and per metric; the verdict
     reports each, and PASS needs the primary (`ridge_map` `pow_rel`) on every world.
   - (b) Pool the held-out worlds into one contrast.

## Lints checked

A2 (F44 cases inventoried by sha in the probe's json), A4 (one split, the same masks across worlds), A10 (probe timed
first), A14 (new outputs per version), A15 (worlds built by F44's builder, r13 reproduced G109's sha in F44), A25,
L23 (train/cal only; the world's cal is the calibration budget and train the score), L92 (absolute control), L96
(fold floor << program SD: the interval, not 3× floor, will bind).
