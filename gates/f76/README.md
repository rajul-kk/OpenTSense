# F76: Leakage feedback the estimators do not model degrades buried-die recovery (RQ3, model mismatch) — **PASS** (valid)

- **Date:** 8 Dec 2026
- **Verdict:** **PASS.** Fitted without the leakage loop and scored on truth that includes it, the field model's
  buried-die RMSE is 1.53× the matched fit's at f = 0.9 (bar ≥ 1.25), and the ratio rises strictly over
  f = 0.5, 0.75, 0.9 (1.08, 1.30, 1.53). Every validity check holds. Prediction (PASS, about 1.6) right.
- **Registration:** [registration.md](registration.md) (snapshotted for commit with the code and records on 8 Dec
  00:20, before the single run; sha256 at the run `e7faeb8b…`, wording edited 9 Dec, see "Wording edit"). Bar
  approved by the student.
- **Record:** [record/result.json](record/result.json) (sha256 `db3d5f1d…`), [record/score_test.json](record/score_test.json).
- **Run:** the registered run plan, once, on 8 Dec (file times: test cases 07:22, `result.json` 07:41): `check_pins.py` (all pins ok,
  else the run would stop), copy of the three dry case sets, `score_arms.py gates/f76/runs/test test f50 f75 f90`,
  `evaluate.py`. Its log was later overwritten by refused relaunches; the outputs' times (07:22 cases, 07:41
  `result.json`) and the pins (34/34 ok when rechecked after the run) stand in for it.

All numbers below come from `record/result.json` and `record/score_test.json` unless marked `loop.json` or
registration. The statistic (registration) is the buried (bot) die's field-model RMSE on the test split, the mean over G84's four test programs of each
program's median.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| Every arm's loop converged | yes (`loop.json`: at most 17 / 28 / 47 iterations at f = 0.5 / 0.75 / 0.9) |
| Non-train rows equal between matched and mismatch | yes |
| Linear arm reproduces G84's recorded test means | yes, worst relative difference 2.4e-12 |

## 2. Result

| f (1/f = safety factor of the hottest linear train case, row 108) | Extra buried-die rise from the loop, mean over all cases and cells, K (`loop.json`) | Matched RMSE, K | Mismatch RMSE, K | Ratio |
|---|---|---|---|---|
| 0.5 | 2.24 | 0.0955 | 0.1031 | 1.08 |
| 0.75 | 3.78 | 0.0964 | 0.1255 | 1.30 |
| 0.9 | 4.98 | 0.0973 | 0.1483 | 1.53 |

Without the loop the buried-die RMSE is 0.0959 K. Refitting on loop truth keeps the error near that baseline (0.0955 to
0.0973 K), and at each f both fits are scored on the same test cases, so the gap between them comes from the
training mismatch. The test ratios sit inside the cal-split noise band seen before registering (registration;
f = 0.9: 1.50 to 1.74).

## 3. Caveats

- One stack (G84's two-die pilot), one leakage model (ASAP7 LVT ratio from G92e) and one estimator scored for the bar.
- The same scale s applies to every case, set by the hottest linear train case (row 108).
- G84 v1 normalises CPU power by the median of per-program mean dynamic CPU powers across all programs, test
  programs included (registration, benchmark caveat).

## Wording edit (9 Dec 2026, after the run)

Internal process notes were removed from the files below after the run. Bars, validity rules, seeds, data and code
logic are unchanged; only prose (in code, docstrings) changed. The pins and records hold the digests at the run, so
`check_pins.py` and pin checks now report these files as changed:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `gates/f76/registration.md` | `e7faeb8bfc65e8e68a728612493808fc0c63117140a1d414731f0bd7633cc5bf` | `94a28d2c72d7aeddd4b2138f890758d254be59345e0a8e125bc59943c3db9977` |
| `gates/f76/evaluate.py` | `2753ed0b2ce34c5d8cb6f64fb56744e1843b94cfbd02518ee7a87bd0d001a136` | `f105fd25c7480e46d03617fe331a18b9c7ba7fdd24077976f53f6a7ba2b5759a` |

## Replay on later code (17 Dec 2026)

`opentsense/bench/cases.py` and `opentsense/bench/metrics.py` changed after the run (15fa2eb, 14 Dec: refusals for misshapen or non-finite predictions and duplicate die names; no arithmetic changed). Rerun of `score_arms.py` and `evaluate.py` on the recorded test cases with that code: `score_test.json` and `result.json` are identical to the record. The registration keeps the pins at the run; the new hashes are recorded here:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `opentsense/bench/cases.py` | `ba4322c2c4859b2a1aad36aae7ae1e6af8b85da862f02316ad32b4d201b0ebbe` | `b973b17aa9aa51b5ae3664c1fbfd1f3ec0729bb0430cae64024aa9d744f9b8ae` |
| `opentsense/bench/metrics.py` | `018e71602d627488ab080f9ef4fbb7e5a8d6c969b13f29a1dc5a8b3e51f3230d` | `55668781b336985affab5b0ebba0f617180c88ff6dc33a245001b28bee157b6e` |
