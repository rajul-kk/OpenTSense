# F45 (G87) Registration: does calibrating a wrong thermal model help?

Written **25 Nov 2026**, after the dry runs (`dry/sim2real-v1..3`, `dry/grid2d-v4`, `dry/grid-oof-v5`, `dry/means-v6a`,
`dry/blend-v6b`; see [draft.md](draft.md)) and **before** any estimator reads a held-out world's `test` split.
The bars follow the owner's decisions of 25 Nov.

## 1. Question and framing

Estimators are fitted on simulation (the bond R'' × sink-HTC grid) and then read a world whose model differs. Can a
calibration that uses **only the true world's cal-split readings** (no power, no fields; row 20 Q1) beat the simple
baseline on that world? The held-out worlds are off the grid (no inverse crime), and one has a different solver
(3D-ICE), which the grid parameters cannot express.

## 2. Sealing and single pass

- The `test` splits of the four held-out worlds below stay sealed until this file, [run.py](run.py),
  [calibrate.py](calibrate.py) and [../../tests/test_f45_run.py](../../tests/test_f45_run.py) are queued.
- One command, run once: `python gates/f45/run.py gates/f45/runs/gated`. It refuses to run if
  `runs/gated/started.json` exists; that marker (with the input hashes) is written before any test split is read,
  so a crash after scoring cannot be retried silently.
- Every case set is checked against its pinned SHA-256 (`run.PINNED`) before scoring.

## 3. Worlds (all G109-v2 g71 case sets: 240 train / 80 cal / 80 test, 4 test groups, same split and groups)

| Role | Worlds | Built by |
|---|---|---|
| Calibration grid (18) | bond tiers r13, r10, r5, r2p5, r1p2, r0p3 × HTC {0.7, 1, 1.4} | [worlds.py](worlds.py) (HTC 1 = F44's tiers) |
| Held-out, parametric (3) | `x7_h0.85` (R'' 7, HTC ×0.85), `x3.5_h1.2`, `x0.6_h0.8` | [worlds.py](worlds.py) |
| Held-out, cross-solver (1) | `ice_r13_h1`: 3D-ICE truth on the G71 stack as built; R from PACT | [cross_solver.py](cross_solver.py) |

`ice_r13_h1` is r13 with only T and readings replaced (verified: every other array identical; noise draws equal to
5.2e-6 K, float32 rounding). Its 3D-ICE truth is a 21-map basis of actual case maps, with 3 direct solves inside the Tmap 3-decimal bound
(`runs/cases/ice_r13_h1.json`, `world.check`). Over all 400 cases the Tmap bound is at most 0.0042 K (case 248,
1 + sum |c| = 8.40), against 0.1 K sensor noise (`record/2026-11-25_worlds/tmap-bound.txt`). 3D-ICE ran in the Docker image
`sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8` (the one used for the PACT captures). The
dry-only dev worlds (`dry/dev_worlds.py`) are never scored here.

## 4. Arms, contrasts and decision rules

Estimator: `ridge_map` (F43's best learned), fitted on each grid world's full `train`; g71 `bot` (buried) die.

Arms (scored on each held-out world's `test`):
- `uncalibrated`: the nominal (`r13_h1`) model.
- `recentred`: the nominal model with readings shifted by (world cal mean - nominal train mean).
- `calibrated` (registered arm, row 21, [calibrate.py](calibrate.py)): theta-hat = the (log R'', log HTC) on the grid box
  where a quadratic surface through the 18 grid worlds' simulated **cal-split** mean readings is nearest the world's
  cal mean; T = the bilinear mix of the 4 bracketing grid models; P = the same mix with readings re-centred per model.
- `control`: the same arm with all weight on the worst cal-reading match (largest distance to the grid worlds' train
  means), never the nearest world or nominal (defined absolutely).

Statistic: `metrics.bootstrap_diff` (mean over the 4 test groups of each group's median, arm - baseline, so negative
favours the arm; 10,000 group resamples, seed 0). Floor SDs (row 21): the max over the 3 dev worlds of the registered
contrast's (calibrated - baseline) fold-seed SD in `dry/blend-v6b.json`: `pow_rel` **0.0038**, peak **0.0953 K**; k = 3.

| Contrast | Metric | Baseline | Classes (`run.classify`) |
|---|---|---|---|
| primary | `pow_rel` | `recentred` | better: diff <= -3 floor and CI upper < 0; worse: diff >= 3 floor and CI lower > 0; tie: abs(diff) < 3 floor; non-inferior: CI upper < 3 floor |
| peak (reported) | peak error K | `uncalibrated` | same classes, floor 0.0953 K |
| control | `pow_rel` | `calibrated` | the control fails when it is `worse` |

Verdict (`run.verdict`):
1. **INCONCLUSIVE** if the control fails to fail on any of the 4 held-out worlds (owner, 25 Nov).
2. **PASS** if the primary contrast is `better` on all 3 parametric worlds **and** `non_inferior` on `ice_r13_h1`.
3. **FAIL** otherwise (including a tie or inconclusive primary on a parametric world).

Peak contrasts, scores of every arm, theta-hat, blend weights, the nearest and anti worlds are reported per world; they
do not enter the verdict.

## 5. Dry predictions (dev worlds, out of fold; not the held-out worlds)

From `dry/blend-v6b.json`:
- primary `pow_rel`: -0.039, -0.065, -0.077 (all beyond 3 × floor; the dry has seed means, not bootstrap CIs);
- nominal null: 0.000, but optimistic: nominal is itself a grid world, so its cal mean lies on the surface it is
  matched against. `ice_r13_h1` is not a grid world (it differs from r13 by up to 0.46 K), so its predicted
  `non_inferior` is less certain;
- control minus calibrated (`pow_rel`, from the per-seed scores): +0.117, +0.263, +0.822 on the dev worlds and
  +0.068 on nominal (all beyond 3 × floor, so the control fails as intended);
- peak vs uncalibrated: -0.21, -0.28, -0.35 K, so dev 7.5 and dev 1.8 would be ties under 3 × 0.0953 = 0.286 K.

Predicted verdict: PASS. The test split has 4 groups only, so the CI is wide; a primary within 3 floors of 0 on any
parametric world gives FAIL.

## 6. Known limits (stated before the run)

- R for the 3D-ICE world is PACT's, so the bin operator used by R-based estimators is not 3D-ICE's (`ridge_map` does
  not use R).
- The floor comes from 3 dev worlds and 3 fold seeds; the floor SD of the held-out worlds themselves is not measured.
- One estimator (`ridge_map`) and one die (`bot`); `field_model` and `bayes_ref` are out of scope for this gate.
- All worlds share one sensor-noise realisation (`make_cases` uses one seed), so the cal-mean match carries no
  noise. A lab's cal mean would carry about 0.1 K / sqrt(80) per sensor, about 0.045 K over the 16 sensors, against
  1.85 K for the smallest bond step (`dry/means-v6a.json`).
- Seal disclosure: building and checking `ice_r13_h1` compared its T with r13's over all 400 cases, test included
  (`world.check.ice_vs_pact_max_K`, and the T-only difference check). No estimator was fitted or scored on test.
- Non-inferiority on `ice_r13_h1` is registered on `pow_rel` only; `result.json` also holds the peak contrast's
  `non_inferior` class, and the README reports both.

## 7. Design checks

Every case set sha-pinned, one split and the same groups across worlds, asserted, dry timed: 7.5 min
of fits for v6b, `wall_s` 450, versioned dry outputs; the crashed v6b log is kept, 3D-ICE basis checked against direct
solves; worlds built by F44's builder, every number above cites a dry json, dry used train/cal only; the
world's cal is the calibration budget, absolute control, the 4-group interval, not 3 × floor, is likely to
bind.

_Wording edited on 9 Dec 2026, after the run, to drop internal process notes; bars, rules, seeds and pins unchanged. The record holds the digest of the bytes at the run, which are in git history._
