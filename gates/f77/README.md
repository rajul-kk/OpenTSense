# F77: Estimators trained on default activity recover real-activity buried dies worse (RQ3, model mismatch) — **PASS** (valid)

- **Date:** 8 Dec 2026
- **Verdict:** **PASS.** With train cases spread by the default-activity map (def_shape) and scored on G84's
  real-activity test cases, the buried die's field-model RMSE is 8.02× the linear (real-activity) fit's (bar ≥ 2.0) and
  the Bayes power error is 1.31× (bar ≥ 1.10). Every validity check holds. Prediction (PASS, field ratio well above 2,
  Bayes power about 1.2) right.
- **Registration:** [registration.md](registration.md) (snapshotted for commit with the code and records on 8 Dec
  00:20, before the single run; sha256 at the run `71d07b00…`, wording edited 9 Dec, see "Wording edit"). Bar
  approved by the student.
- **Record:** [record/result.json](record/result.json) (sha256 `ce880b0f…`), [record/score_test.json](record/score_test.json),
  [record/run.log](record/run.log).
- **Run:** the registered run plan, once, on 8 Dec (ended rc=0 at 15:22): `check_pins.py` (41/41 ok),
  `build.py gates/f77/runs/test gates/f76/runs/dry/Rb.npy test`, `evaluate.py gates/f77/runs/test`. A cal-split
  rerun just before measured 3.12 GB peak RAM and 736 s, and reproduced the dry `score_cal.json` byte for byte
  (8 Dec 15:15).

All numbers below come from `record/result.json` and `record/score_test.json` unless marked registration. The
statistic (registration) is the buried (bot)
die's score on the test split, the mean over G84's four test programs of each program's median.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| Each arm's first rebuilt train case matches a direct solve with the saved PACT operator | yes, worst 5.5e-13 K (tolerance 1e-6 K, registration) |
| G84's first train case decomposes into dark field + Rb × block power | yes, 2.0e-6 K and 1.1e-7 relative bin power |
| Cal/test rows equal G84's, train rows differ | yes, both arms |
| Linear arm reproduces G84's recorded test means | yes, worst relative difference 2.4e-12 |

## 2. Result (buried die, test split)

| Arm | Field-model RMSE, K | Bayes power error (relative) | Field ratio to linear | Power ratio to linear |
|---|---|---|---|---|
| linear (real activity) | 0.0959 | 0.359 | 1 | 1 |
| def_shape (default map, real level) | 0.769 | 0.468 | **8.02** | **1.31** |
| def_full (default map and level, no bar) | 24.66 | 2.149 | 257 | 5.99 |

Both bar ratios sit near the cal-split values seen before registering (registration: 8.6× and 1.26×); the field
ratio is below the cal noise band (8.45 to 10.26) and the power ratio above it (1.21 to 1.26), both far past their
bars. The
default level (def_full) overstates the CPU block about 3× and the TPU block about 1.8× (`levels_W` against
`real_block_W_train_mean`), and def_full also replaces each case's power level with that fixed default; the field model trained this way
scored 24.66 K on the buried-die test statistic.

## 3. Caveats

- One stack (G84's two-die pilot), only the train cases changed, and one default-activity map per design (G72).
- G84 v1 normalises CPU power by the median of per-program mean dynamic CPU powers across all programs, test
  programs included (registration, benchmark caveat).

## Wording edit (9 Dec 2026, after the run)

Internal process notes were removed from the files below after the run. Bars, validity rules, seeds, data and code
logic are unchanged; only prose (in code, docstrings) changed. The pins and records hold the digests at the run, so
`check_pins.py` and pin checks now report these files as changed:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `gates/f77/registration.md` | `71d07b00b4cc31d15e1dc470700f0092abeeefe53c73e614b7eeba29f7cabdaa` | `95f73e19e10be5bf50dcec2adecbaeca9a0ac2631b84e9ed0a84f257b6e2a16d` |
| `gates/f76/evaluate.py` | `2753ed0b2ce34c5d8cb6f64fb56744e1843b94cfbd02518ee7a87bd0d001a136` | `f105fd25c7480e46d03617fe331a18b9c7ba7fdd24077976f53f6a7ba2b5759a` |
| `gates/f77/evaluate.py` | `b8cf2b76f532eb379e876c5ed5cedb2efbb07d642e3613edeaa207cb02b638ed` | `c732d5735460ca648d9d79ea4a66948c1ad227d4c9985f9d09f85c3d3dfcca63` |

## Replay on later code (17 Dec 2026)

`opentsense/bench/cases.py` and `opentsense/bench/metrics.py` changed after the run (15fa2eb, 14 Dec: refusals for misshapen or non-finite predictions and duplicate die names; no arithmetic changed). Rerun of `build.py` and `evaluate.py` with that code: `score_test.json` and `result.json` are identical to the record. The registration keeps the pins at the run; the new hashes are recorded here:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `opentsense/bench/cases.py` | `ba4322c2c4859b2a1aad36aae7ae1e6af8b85da862f02316ad32b4d201b0ebbe` | `b973b17aa9aa51b5ae3664c1fbfd1f3ec0729bb0430cae64024aa9d744f9b8ae` |
| `opentsense/bench/metrics.py` | `018e71602d627488ab080f9ef4fbb7e5a8d6c969b13f29a1dc5a8b3e51f3230d` | `55668781b336985affab5b0ebba0f617180c88ff6dc33a245001b28bee157b6e` |
