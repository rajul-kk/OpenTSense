# F68 Registration: does posterior certainty rank base-die sensor layouts on unseen programs?

Registered 3 Dec 2026 after dry v2 (`dry/layout2.py`, cal: PASS), the runner rehearsal on F46's 5 spent programs
(`run.py dry`: INCONCLUSIVE, pooled 0.660); the bars were kept unchanged after the rehearsal. Expected outcome,
disclosed before the run:
INCONCLUSIVE or FAIL (the rehearsal's k = 1 spread rel 0.189 < 0.20 and pooled 0.660 < 0.70). This file is snapshotted
for commit before the sealed run.

## 1. Question and design (dry v2)

On S2 (G109's 9-die stack, 22 x 22 powered crop, 8 sensors per buried die, noise 0.1 K), add k = 1, 2, 4, 8 sensors
to the base die at 100 distinct random layouts per k (plus k = 0 and G109's 8 sites as references). For each layout:
the field model (`GaussianField`, energy 0.9999, fitted once on G109's 12 train programs) estimates the base die; the
error is the base-die peak error, mean over 4 shared noise replicates of the mean over programs of the program
median. Scores (lower = better layout): `cert` (root-mean posterior SD on the base die, readings-independent),
`hot_dist`, `hot_min` (distance to the train-mean hotspot), `cover`, `random` (control). Concordance: Harrell's c
over same-k layout pairs with untied error.

## 2. Bars (`layout2.evaluate`)

| Rule | Condition |
|---|---|
| Precondition | at k = 1 and 2: (p90 - p10) / median >= 0.20 and p90 - p10 >= 0.05 K; else **INCONCLUSIVE** |
| Pooled | `cert` c >= 0.70 |
| Margins | `cert` - `hot_dist` >= 0.05, `cert` - `cover` >= 0.05, `cert` - `hot_min` >= 0.03 |
| Every k | `cert` c >= 0.60 at each k |

**PASS** iff the precondition and all bars hold; **FAIL** otherwise; **INVALID** on any integrity or validity
failure (below). No p-value (layout pairs share programs and noise).

## 3. Data: 6 fresh programs

bubblesort, ctl-string, fasta, sqrt, levenshtein, cnt: the first 6 eligible in F51's BEEBS draw order (rng 5151,
continued), captured by F51's unchanged pipeline (`gates/f51/capture/run.sh f68-v1`). Never simulated thermally,
never scored. Disjoint from G109's 20, F46's 5 and F51's 5 (checked by the runner).

## 4. Run (`run.py gated`, on one Kaggle CPU session)

1. The kernel (`kaggle_kernel.py`) checks every bundled file against `bundle.sha256.json` and `run.py` against
   `RUN_SHA`; runs `run.py dry` (must reproduce F46's `s2_workload` 987199d6... with every check holding); only then
   `run.py gated`.
2. Integrity: every file read must equal its `PINNED` sha at read time and again before any score enters the record;
   G109's dyn reader and S2 recipe reproduce G109; plumbing <= 0.01 K; 6 distinct registered programs.
3. Cases: F46's recipe (`workload_powers`, `case_set`), case seed 6868; contract (sensors, R, dies, noise, shape)
   equal to G109's.
4. Evaluation: `layout2.evaluate`, fitted on G109 train, layout seed **6869** (fresh; dry v2 and the rehearsal used
   268).
5. Validity (INVALID if any fails): exactly 100 distinct layouts per k, each of k distinct in-bounds sites; finite
   outputs; pooled `random` c in [0.45, 0.55]; median `cert` falls with k; `cert` independent of the readings; the
   field model at G109's 8 sites beats Average.
6. Record: `result.json` (verdict, reason, per-k and pooled concordance, spreads, references, per-program diagnostics,
   input hashes); test temperatures are never printed.

**Single pass:** a gated push is spent once its kernel reaches `run.py gated`; the push is logged before it is
made. A failure before that point (bundle, mount, dry rehearsal) may be
relaunched from the same bundle. INVALID exits 1 and is reported, never re-run.

## 5. Pins

| Pin | sha256 |
|---|---|
| `gates/f68/run.py` (checked by the kernel as `RUN_SHA`) | `233d10479a9601713d9de75e5e6a9c759f805d6fef159a978637b292d6d78287` |
| `gates/f68/pins.json` (checked by `run.py` as `PINS_SHA`): 669 files, every code and data file the gated run reads, 132 of them the f68-v1 capture's windows, power reports and timelines | `044b61f2bec3ad5c208275ed1da9bcc5aada7a32129c597efe63a73cd9498a45` |

Seeds: cases 6868, layouts 6869. The capture (`gates/f51/capture/runs/f68-v1`, 3 Dec, 15,297 s) passed F51's
`check.py` for all 6 programs (20 windows each, 68,306 annotated pins per window). Final local dry rerun of the
registered `run.py`: F46's `s2_workload` reproduced (987199d6...), INCONCLUSIVE, pooled 0.660.

## Design checks

One population per comparison (same programs, noise and fit for every layout); test temperatures never printed;
bars, seeds and programs fixed here, after the rehearsal but not tuned to it; per-k and per-program results
reported; each verdict reachable (fixture tests in `tests/test_f68_run.py`); no p-value.

## Amendment 1 (4 Dec 2026, before any gated run; the sealed run is unspent)

Kaggle push v1 (`rajulkabir/opentsense-f68-run`) stopped in the kernel's dry rehearsal: on Kaggle's CPU the G109 S2
recipe check found `readings` not bit-equal, while P, R and T (float32) were. Readings are float64 sums of the
solved field and the noise, so their last bits change across BLAS builds. The gated step never started.

Change: `run.py` compares the rebuilt G109 S2 set (and, in dry mode, F46's `s2_workload`) key by key. Every key must
be exactly equal except `readings`, which must agree within READ_TOL = 1e-4 K (0.1% of the 0.1 K sensor noise). The
maximum deviations are recorded (`g109_readings_dev_K`, `f46_readings_dev_K`; both 0.0 locally). The Kaggle kernel
copies the bundle to /tmp so its output holds only the records. Bars, design, programs, seeds and `pins.json`
(044b61f2...) are unchanged. New `run.py` sha256 (kernel `RUN_SHA`):
`5c1bfc8804fbc4f051bd692a38451f6d5c03b6442f41d84a9f3667b8df66422b`.

_Wording edited on 9 Dec 2026, after the run, to drop internal process notes; bars, rules, seeds
and pins unchanged (see README)._
