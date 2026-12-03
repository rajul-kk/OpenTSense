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

## Dry v4: leave-one-world-out on the bond × HTC grid (25 Nov; `dry/grid2d.py`, `dry/grid2d-v4.json`)

g71 `bot`, `ridge_map`, fitted on each grid world's train, scored in-sample on the left-out world's train; the pick
uses that world's cal mean readings. Peak error K / `pow_rel` (table generated from the json):

| World | Pick | Reflected | recentred peak / pow | calibrated peak / pow | control peak / pow |
|---|---|---|---:|---:|---:|
| r13_h0.7 | r10_h0.7 | r13_h1.4 | 6.836 / 0.182 | 0.307 / 0.083 | 11.568 / 0.355 |
| r13_h1.4 | r10_h1.4 | r13_h0.7 | 5.326 / 0.140 | 0.387 / 0.084 | 12.799 / 0.235 |
| r10_h0.7 | r5_h0.7 | r13_h1.4 | 7.145 / 0.182 | 0.200 / 0.149 | 11.890 / 0.348 |
| r10_h1 | r13_h1 | r13_h1 | 0.169 / 0.090 | 0.242 / 0.090 | 0.169 / 0.090 |
| r10_h1.4 | r13_h1.4 | r13_h0.7 | 5.035 / 0.165 | 0.247 / 0.091 | 12.513 / 0.256 |
| r5_h0.7 | r2p5_h0.7 | r13_h1.4 | 8.102 / 0.195 | 0.116 / 0.163 | 12.871 / 0.364 |
| r5_h1 | r2p5_h1 | r13_h1 | 0.776 / 0.156 | 0.117 / 0.164 | 0.776 / 0.156 |
| r5_h1.4 | r2p5_h1.4 | r13_h0.7 | 4.128 / 0.230 | 0.119 / 0.164 | 11.602 / 0.312 |
| r2p5_h0.7 | r1p2_h0.7 | r13_h1.4 | 8.861 / 0.221 | 0.113 / 0.153 | 13.656 / 0.382 |
| r2p5_h1 | r1p2_h1 | r13_h1 | 1.523 / 0.199 | 0.115 / 0.154 | 1.523 / 0.199 |
| r2p5_h1.4 | r1p2_h1.4 | r13_h0.7 | 3.386 / 0.281 | 0.117 / 0.155 | 10.867 / 0.356 |
| r1p2_h0.7 | r0p3_h0.7 | r13_h1.4 | 9.243 / 0.242 | 0.158 / 0.123 | 14.050 / 0.388 |
| r1p2_h1 | r0p3_h1 | r13_h1 | 1.899 / 0.228 | 0.156 / 0.125 | 1.899 / 0.228 |
| r1p2_h1.4 | r0p3_h1.4 | r13_h0.7 | 3.010 / 0.307 | 0.155 / 0.128 | 10.491 / 0.384 |
| r0p3_h0.7 | r1p2_h0.7 | r13_h1.4 | 8.912 / 0.265 | 0.092 / 0.163 | 13.728 / 0.408 |
| r0p3_h1 | r1p2_h1 | r13_h1 | 1.570 / 0.242 | 0.092 / 0.164 | 1.570 / 0.242 |
| r0p3_h1.4 | r1p2_h1.4 | r13_h0.7 | 3.340 / 0.313 | 0.092 / 0.166 | 10.812 / 0.394 |

- **pow_rel, calibrated vs re-centred:** 15 wins, 1 tie (`r10_h1`: the pick is nominal, so the arms coincide),
  1 loss (`r5_h1`, 0.164 vs 0.156).
- **Peak:** calibrated is 0.09-0.39 K against re-centred 0.17-9.24 K; the only loss is `r10_h1` (0.242 vs 0.169).
- **The reflected control is broken:** nominal is the top bond tier, so the R'' mirror never exists on the grid. Every
  reflection is `r13` with the HTC flipped, or nominal itself; on 5 of 17 worlds it equals re-centred and cannot fail.
  Replaced in v5 by `anti`, the worst cal-reading match, never the pick or nominal.
- **Optimistic in two ways:**
  - every pick kept the world's own HTC (leave-one-out keeps its column), while the held-out worlds are off-grid in
    HTC, so v5 adds a pessimistic pool without that column;
  - scoring is in-sample, so v5 scores out of fold (grouped 5-fold in train, fold seeds 0-2), which is also the floor.
- **Cost:** 838 s of fits (18 worlds × 3 estimators), mostly `field_model`.

## Dry v5: out of fold on the grid (25 Nov; `dry/grid_oof.py`, `dry/grid-oof-v5.json`)

`ridge_map`, g71 `bot`, grouped 5-fold inside train, fold seeds 0-2; nearest-pick arm, anti control.
- `loo` pool (the world's own HTC column kept): calibrated - re-centred `pow_rel` < 0 on 15 of 17 worlds, but beyond
  3× the floor (0.073) on only 5; the mid-bond worlds gain only -0.017 to -0.068.
- `excl_htc` pool (its HTC column removed): calibrated never helps `pow_rel`; picks trade bond for HTC
  (`r1p2_h1.4` -> `r0p3_h1`).
- Floor (max SD over worlds across fold seeds): `loo` 0.024 / 0.082 K, `excl_htc` 0.105 / 0.241 K, set by picks that
  flip between folds.
- **Verdict on the nearest-pick arm:** predicted not to PASS on interior worlds.

## Dry v6a: means only (`dry/means.py`, `dry/means-v6a.json`)

A quadratic surface in (log R'', log HTC) over the other grid worlds' mean readings recovers each left-out world's HTC
within about 2% and R'' within about 25%. In nominal, the cal-vs-train mean gap (workload mix) is 1.22 K against
1.85 K for the r13-r10 step, so matching a cal mean against train means mixes workload with parameters.

## Dry v6b: continuous calibration (`dry/blend.py`, `dry/blend-v6b.json`)

Three dry-only interior worlds (`dry/dev_worlds.py`, values disjoint from the held-out worlds) plus nominal as the
null. theta-hat from the surface; the blend mixes the 4 bracketing grid models bilinearly (T as predicted, P from
readings re-centred per model). `blend_cal` fits the surface to the grid's cal means (same workloads as the world's
cal), `blend_tr` to its train means. Mean over fold seeds (SD):

| World | `pow_rel` blend_cal - re-centred | nearest - re-centred | anti - re-centred | peak K blend_cal - uncalibrated |
|---|---:|---:|---:|---:|
| dev 7.5 / 1.15 | -0.039 (0.001) | +0.062 (0.074) | +0.078 | -0.212 |
| dev 1.8 / 0.9 | -0.065 (0.004) | -0.017 (0.001) | +0.198 | -0.283 |
| dev 0.45 / 0.75 | -0.077 (0.001) | -0.043 (0.002) | +0.745 | -0.352 |
| nominal (null) | 0.000 (0.000) | +0.003 | +0.068 | -0.001 |

- `blend_tr` is within 0.002 (`pow_rel`) and 0.04 K (peak) of `blend_cal` everywhere.
- Re-centring ruins the peak (it is 1.6-7.1 K worse than uncalibrated on the dev worlds), so peak is contrasted
  against uncalibrated.
- At nominal the blend is the nominal arm, so the cross-solver world (nominal stack) is predicted a null contrast.
- Cost: about 10 min (3 seeds × 5 folds × 18 `ridge_map` fits), medium slot.

## Design (superseded by registration.md and decisions row 21: the nearest pick and the reflected control below were replaced by the blend and the anti control)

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
