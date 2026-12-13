# F50 Registration: clock-gated CPU power levels and G110's estimators

Written 27 Nov 2026, after the dry run (`draft.md`, `dry/summary-v2.json`, `dry/est-v1/summary.json`,
`dry/control_cal-v1.json`) and before any gated power ratio exists for a test program. Bars: proposed in the dry
report and approved by the owner on 27 Nov 2026 ("do your bars go ahead"). Part (b), real clock-gate insertion, is
not part of this run; it stays an open owner question.

## 1. Sealing and single pass

- The test programs of G84's pinned split (sha `7cfeaae4...`) were already scored once by G110. F50 adds no
  estimator, hyperparameter or threshold chosen on test: the estimators are G110's frozen ones (`average`,
  `field_model`, `bayes_ref`, `ridge_map`, `opentsense/bench`), fitted on train and scored on test exactly as
  `gates/g110/run.py` `_score_seen`.
- No gated power ratio for a test program has been computed. `dry/gating.py` refuses test programs unless called with
  `--gated`, which is used only in the commands below, after this file, `run.py` and its test are queued.
- The run happens once. A failed control is reported, not re-run to pass.

## 2. Inputs

| Input | Path | SHA-256 |
|---|---|---|
| Train/cal gating rows (dry, 339 windows of the 16 train/cal programs) | `gates/f50/dry/gating-v2.jsonl` | `da8a5a8b...f07bd2` |
| G109's TT CPU result | `gates/g81b/runs/g109-ibex-tt/result.json` | `4f1978cb...12949c` |
| G110's recorded test scores (control) | `gates/g110/record/gated/result.json` | `b88d5c62...f836f83` |
| Test gating rows (gated run, 80 windows of the 4 test programs) | `gates/f50/runs/gated/gating-test.jsonl` | written by step 1 |

## 3. Arms

Per program, ratio = mean over its windows of the arm's power / the ungated power (`dry/gating.py`, method in
`draft.md`). Each program's dyn_W is scaled by its ratio and the g71 (`bot`) and S2 (`base`) case sets are rebuilt
by G84's `make_cases.main` (spec v2, same split, stacks, sensors, seeds).

| Arm | dyn_W | CPU budget | Role |
|---|---|---|---|
| `ungated` | G109's | G84's | control and reference |
| `flop` | x flop ratio | G84's (fixed) | reported |
| `tree` | x tree ratio | G84's (fixed) | **gated** |
| `flop_budget`, `tree_budget` | x ratio | x the train-median gated/ungated level | reported |

Declared: with a fixed budget, G84's train-median normaliser keeps the median program at the same watts in every arm
(dry: g71 train-median die power 1.477 / 1.481 / 1.494 W for ungated / flop / tree). So `tree` tests a wider relative
spread across programs at the same watts. The `_budget` arms model a chip that draws less overall; they are
reported with the same statistic and threshold but do not set the verdict.

## 4. Statistic and bar

Statistic: G110's mean over test groups of each group's median error, primary die, paired by group; difference
`arm - ungated`, 10,000 group-bootstrap resamples (seed 0) for the 95% CI (reported; 4 test groups).

**PASS** if all hold:
1. Control: the `ungated` arm's test scores equal G110's record (`primary.{g71,s2}_ideal`) within 1e-6 for all four
   estimators, peak error and power error. (Dry, on cal: the rebuilt and G109's sets score within 2.7e-15.)
2. `tree - ungated` peak error (K) <= +0.03 K for `ridge_map` and for `field_model`, on g71 and on S2 (point
   difference).

**FAIL** if the control fails or any of the four bar differences exceeds +0.03 K. Everything else (flop, budget
arms, power error, `bayes_ref`, `average`) is reported, not gated.

Dry prediction (train CV): `tree - ungated` about -0.05 K (ridge, g71), -0.045 K (field, g71), -0.03 K (ridge, S2),
-0.01 K (field, S2): PASS. Budget arms: unpredicted (the dry run did not build them).

## 5. Commands (once, in order, each under a memory slot, logged)

1. `python gates/f50/dry/gating.py --gated gates/f50/runs/gated/gating-test.jsonl <the 4 test programs>`
   (light-medium, about 80 x 7 s).
2. `python gates/f50/run.py gates/f50/dry/gating-v2.jsonl gates/f50/runs/gated/gating-test.jsonl gates/f50/runs/gated`
   (medium; 10 case-set builds 32-98 s each, 10 scoring units).

Record: `record/gated/result.json` and `manifest.json` copied from `runs/gated/`, README with the verdict table.

Design checks: input hashes above; control against G110's record, same split; normaliser on train only;
test ratios computed only in the gated run, no rerun floor on test; the bar is a fixed margin of 3x G110's g71
floor SD, G84's builder and G110's scorer unchanged except `make_cases.CaseSpec.cpu_scale`, default 1.0,
both steps resume per unit, all gated inputs listed; the test programs' VCD headers and power files loaded by the same code, names only, no
values: 4 programs, 80 windows, none missing a net or a power file, `dry/test_inputs_check-v1.json`, thresholds fixed here, not on test.

Builder: `gates/g84/make_cases.py` sha `58693990...97582` (G109 built its sets with `94df82b0...`; the file has
been edited since, by the G109 amend work and by `cpu_scale`). Rebuilding a set twice gives T and P bit-identical and
`readings` within 5e-14 K (`dry/builder_check-v1.json`: the arrays are not byte-equal for that reason), and the cal
scores of the rebuilt and G109's sets agree to 2.7e-15 (`dry/control_cal-v1.json`). Hence the 1e-6 control, not a sha
match. `run.py` checks the three pinned input hashes above and that every program has one gating row per kept window
before computing anything.

_Wording edited on 10 Dec 2026 to drop internal process notes; bars, rules, seeds and pins unchanged._
