# F72 Registration: does posterior certainty rank base-die sensor layouts on a 12-die stack, on unseen programs?

Registered 4 Dec 2026 after F71's depth sweep (dry), the runner rehearsal on F68's 6 spent programs (`run.py dry`:
INCONCLUSIVE, pooled 0.645), with F68's bars unchanged. F72 is run for the record: the buried-die design-rule
direction was dropped before registration, and the student chose to run F72 anyway. Expected outcome, disclosed before the run: **INCONCLUSIVE or FAIL** (the rehearsal missed the k = 1 spread,
pooled 0.70, the `hot_dist` margin and the k = 1 floor; the pre-rehearsal forecast of about 0.75 is superseded). This
file is snapshotted for commit before the sealed run.

## 1. Question and design (F68's, stack changed)

On S2 rebuilt with 11 DRAM core dies (12 dies; `gates/f71/dry/depth.py` `s2_n(11)`, operator `op-n11`), 22 x 22
powered crop, 8 sensors per buried die, noise 0.1 K, add k = 1, 2, 4, 8 sensors to the base die at 100 distinct
random layouts per k (plus k = 0 and G109's 8 sites as references). The field model (`GaussianField`, energy 0.9999)
is fitted once on G109's 12 train programs rebuilt on the 12-die stack with G109's recipe and seed. Error per layout:
base-die peak error, mean over 4 shared noise replicates of the mean over programs of the program median. Scores
(lower = better layout): `cert` (root-mean posterior SD on the base die, readings-independent), `hot_dist`,
`hot_min`, `cover`, `random` (control). Concordance: Harrell's c over same-k layout pairs with untied error, half
credit on score ties.

## 2. Bars (F68's, unchanged; `layout2.evaluate`)

| Rule | Condition |
|---|---|
| Precondition | at k = 1 and 2: (p90 - p10) / median >= 0.20 and p90 - p10 >= 0.05 K; else **INCONCLUSIVE** |
| Pooled | `cert` c >= 0.70 |
| Margins | `cert` - `hot_dist` >= 0.05, `cert` - `cover` >= 0.05, `cert` - `hot_min` >= 0.03 |
| Every k | `cert` c >= 0.60 at each k = 1, 2, 4, 8 |

**PASS** iff the precondition and all bars hold; **FAIL** otherwise; **INVALID** on any integrity or validity
failure. Concordance is descriptive: layout pairs share programs and noise, so no p-value.

## 3. Data: 6 fresh programs (`draft.md` "Fresh programs", "Eligibility")

mergesort, duff, frac, compress, dijkstra, nettle-arcfour: the first 6 eligible after F68's draw in F51's BEEBS order
(rng 5151), captured by F51's unchanged pipeline (`gates/f51/capture/run.sh f72-v1`). Never simulated thermally,
never scored. Disjoint from G109's 20, F46's 5, F51's 5 and F68's 6 (checked by the runner).

## 4. Run (`run.py gated`, local CPU, once)

1. Integrity: `record/gated/started` is created exclusively before any input is read and kept on a crash, so a second
   start refuses. `pins.json` must equal `PINS_SHA`; every file read must equal its pinned sha at read time and again
   before any score enters the record. `s2_n(8)` equals G93's S2; the recipe on the 9-die operator rebuilds G109's S2
   (readings within READ_TOL = 1e-4 K, other keys exact); plumbing <= 0.01 K on both stacks; 6 distinct registered
   programs.
2. Cases: F46's recipe (`workload_powers`, `case_set`), case seed **7272**; contract equal to the 12-die fit set's.
3. Evaluation: `layout2.evaluate` fitted on the 12 G109 train programs, layout seed **7273** (the rehearsal used
   F68's 6868/6869).
4. Validity (INVALID if any fails), F68's: 100 distinct layouts per k of k distinct in-bounds sites; finite outputs;
   pooled `random` c in [0.45, 0.55]; median `cert` falls with k; `cert` independent of the readings; the field model
   at G109's 8 sites beats Average.
5. Record: `record/gated/result.json` (verdict, reason, per-k and pooled concordance, spreads, references,
   per-program diagnostics, input hashes); test temperatures are never printed.

**Single pass:** INVALID exits 1 and is reported, never re-run.

## 5. Scope and disclosures

- The rehearsal reused F68's spent programs and seeds; it chose nothing in this file except the corrected wording.
- F68 (9 dies) and F72 (12 dies) differ in programs, seeds, depth and total power together: the result holds for this
  stack and this 6-program draw, not for depth alone.
- F71's depth trend was measured on G109's cal programs, which overstated `cert` by 0.15 on programs outside G109 in
  the rehearsal.

## 6. Pins

| Pin | sha256 |
|---|---|
| `gates/f72/run.py` | `6b1c6b66c101060c2f757fa29319d982f7db7d461567c731a343d1c65ef5b1c6` |
| `gates/f72/pins.json` (`pins.py`; checked by `run.py` as `PINS_SHA`): 676 files, every code and data file the gated run reads, 132 of them the f72-v1 capture's windows, power reports and timelines | `117ac7b852683d95b6adee7fda8cbe3c0518dd7e006c8e48449510dde479d420` |

Seeds: cases 7272, layouts 7273. The capture (`gates/f51/capture/runs/f72-v1`, 4 Dec, 2,499 s) passed F51's
`check.py` for all 6 programs (20 windows each); all 6 timelines and mean dynamic powers parse (no thermal
simulation, no score). Final local dry rerun of the registered `run.py` (`runs/dry2`): every check held, F71's 12-die cal result reproduced,
result identical to the rehearsal (cases 4700d8a4..., same per-k and pooled concordance), INCONCLUSIVE, pooled 0.645.

## Design checks

One population per comparison (same programs, noise and fit for every layout); test temperatures never printed;
bars, seeds and programs fixed before the run (F68's bars kept); per-k and per-program results reported; no p-value.

_Wording edited on 9 Dec 2026, after the run, to drop internal process notes; bars, rules, seeds
and pins unchanged (see README)._
