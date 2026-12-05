# F50b Registration: real clock gating and G110's estimators

Registered 28 Nov 2026 after the train/cal dry run (`../README.md` section 5, `dry/levels-v1.json`,
`dry/est-v1/summary.json`). Bar chosen by the owner (option A, 28 Nov). This file is queued before any test-program
step on the gated layout.

## 1. Sealing and single pass

- G84's pinned test programs (matmult-int, md5sum, nsichneu, qrduino: 4 groups, 80 windows) were scored once by G110
  and once by F50 part (a). F50b adds no estimator, hyperparameter or threshold chosen on test: G110's frozen
  estimators, fitted on train, scored on test by `gates/g110/run.py` `_score_seen`, through part (a)'s
  `gates/f50/run.py` `build_and_score`.
- No test program has been simulated or powered on the gated layout. `capture.sh` refuses test programs without
  `--sealed`; `compare_levels.py` and `estimators.py` refuse them outright.
- Before this file was queued (A26), `check_test_inputs.py` loaded every gated-only input that exists before the
  capture, by metadata only (G109's test hex, windows, run.log RESULT lines, timeline.csv; part (a)'s test row keys):
  all passed (`dry/test-inputs.json`). The scorer's controls and plumbing were run on train/cal data with scoring
  stubbed out; no test score was computed.
- Order: (1) this file queued; (2) the sealed capture, one program per call, checked for completeness only by
  `capture.sh` (RESULT equal to G109's, every report complete), with no level or ratio printed or stored; (3) one scoring run.
  Each step happens once. A failed control is reported as a FAIL (`run.py` writes the record with the reason), not
  re-run to pass.

## 2. Inputs (full hashes in `run.py` `PINNED`; the run exits if any differs)

| Input | Path | SHA-256 |
|---|---|---|
| Gated layout and every capture input (the sealed run's `inputs.sha256` must equal this file) | `runs/traincal/inputs.sha256` | `dbc4f6c8...e79e7010` |
| Train/cal real levels | `dry/levels-v1.json` | `32777a83...b5bb901f` |
| Part (a)'s test rows (emulated levels, test flop/tree ratios) | `gates/f50/runs/gated/gating-test.jsonl` | `b51bcd11...d4432353` |
| Part (a)'s record (flop/tree ratios) | `gates/f50/record/gated/result.json` | `6e82fc42...e2b9dd9e` |
| Part (a)'s scored flop and tree units (`g71`, `s2`; npz + json) | `gates/f50/runs/gated/units/{g71,s2}_{flop,tree}.*` | 8 hashes in `run.py` |
| G110's recorded test scores (control 3) | `gates/g110/record/gated/result.json` | `b88d5c62...df836f83` |
| G109's TT result (dyn_W and spatial shape) | `gates/g81b/runs/g109-ibex-tt/result.json` | `4f1978cb...ee12949c` |
| Split and case builder | `gates/g84/dry/cases.json`, `gates/g84/make_cases.py` | `7cfeaae4...`, `03defb21...` |
| G109's test run logs (RESULT lines) | `gates/g81b/runs/g109-ibex-tt/<p>/run.log` | 4 hashes in `run.py` |
| Capture rules | `check_power.py`, `capture.sh`, `capture_each.sh` | `885d257d...527551b8`, `2309de94...bf40641f`, `e4e15d3d...03909912` |

The scorer also checks that the layout files it reads (placement csv, netlist) are the ones hashed in the sealed run's
`inputs.sha256`, and refuses to start on non-empty output or record directories (no cached unit can stand in for a
fresh score).


## 3. Arms and scope

Per program, ratio = mean real gated W / mean ungated W over its windows: train/cal from `dry/levels-v1.json`, test
from the sealed capture (sum of placed instances' total power, `compare_levels.py window_row`). dyn_W scaled by the
ratio; g71 (`bot`) and S2 (`base`) case sets rebuilt by G84's `make_cases.main` (spec v2), as part (a).

| Arm | dyn_W | CPU budget | Role |
|---|---|---|---|
| `ungated` | G109's | G84's | control (rebuilt and rescored; must equal G110's record) |
| `real` | x real ratio | G84's | **gated** |
| `real_budget` | x real ratio | x 0.595 (train-median real/ungated, train only) | reported |
| part (a)'s `flop`, `tree` | part (a)'s pinned units | G84's | reported, for `real - flop` and `real - tree` |

Scope (A27): with G84's fixed CPU budget the uniform part of the real level cancels, so `real` tests only the
relative spread of power between programs; absolute watts enter in `real_budget`. make_cases takes the spatial shape
from G109's ungated `timeline.csv`; only dyn_W's mean comes from the gated layout. The real arm draws about 10% less
than part (a)'s flop arm; how much of that is gating and how much layout, placement and clock tree is not separated
(A4).

## 4. Statistic, controls and bar

Statistic as part (a): mean over the 4 test groups of each group's median error, primary die, paired by group;
95% group-bootstrap CI (10,000 resamples, seed 0) reported.

Controls (each must hold, else FAIL):
1. Capture: the sealed run's inputs equal traincal's; each test program exited 0 with G109's RESULT line; its power
   files, part (a)'s test rows and G109's windows are the same (program, window) keys one for one; every report has a
   Total line, every placed instance (40,848), positive placed power and 56,289 annotated pins (`check_power.py`).
2. Alignment: part (a)'s test flop and tree ratios recomputed from `gating-test.jsonl` equal its record to 1e-12;
   train/cal rows equal part (a)'s windows and ratios (`estimators.py checked_windows`); the train-median real level
   reproduces 0.5946732950077516 to 1e-12.
3. Scoring: the `ungated` arm's test peak error and power error equal G110's record within 1e-6 for every estimator.

**PASS** iff the controls hold and `real - ungated` test peak error <= +0.03 K for `ridge_map` and for
`field_model`, on g71 and on S2 (four point differences, one-sided). A missing or non-finite difference fails.
In words: real clock gating does not degrade G110's estimators' peak error beyond +0.03 K.

Reported, not gated: `real - flop`, `real - tree`, `real_budget - ungated`, power error, `bayes_ref`, `average`, the
CIs, where each test window's real level lands against part (a)'s [tree, ungated] bracket, and map r.

Dry prediction (train CV, `dry/est-v1/summary.json` against part (a)'s `../dry/est-v1/summary.json`): `real -
ungated` = -0.045 K (ridge, g71), -0.040 K (field, g71), -0.024 K (ridge, S2), -0.005 K (field, S2): PASS. Part (a)'s
dry predictions of the same size came out near zero on test, so the expected test differences are about 0 to -0.05 K.

## 5. Commands (from `opentsense/`, each once)

```
python gates/f50/real/check_test_inputs.py                      # done before queueing: dry/test-inputs.json
bash gates/f50/real/capture_each.sh --sealed test matmult-int   # then md5sum, nsichneu, qrduino (one per call: D: space)
python gates/f50/real/run.py test gates/f50/real/runs/gated gates/f50/real/record/gated
```

Outputs: `record/gated/result.json` and `record/gated/manifest.json` (case sets and units stay in `runs/gated`).

Lints checked: A2 (inputs pinned by hash), A4 (design vs design; the 10% below flop not attributed to gating), A10
(dry cost and floor measured), A17 (inputs hashed, resumable per program, sealed inputs = traincal's), A26 (gated-only
inputs loaded before registration; controls and plumbing run on train/cal), A27 (budget scope stated, both arm types).
