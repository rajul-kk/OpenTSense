# F72 draft: does posterior certainty rank base-die sensor layouts on a 12-die stack, on unseen programs?

Written 4 Dec 2026 (student: "keep going" after F71's dry passed its kill rule), before any F72 number is computed.

## Why

F68 (9 dies, S2) failed on fresh programs: `cert` 0.684, level with distance to the hotspot. F71's depth sweep on
G109's cal programs found `cert`'s lead over `hot_min` growing with depth: -0.044 (4 dies) to +0.138 (12 dies), with
`cert` 0.798 at 12 dies (`gates/f71/draft.md`). F72 is F68 on the 12-die stack with fresh programs: the one test that
can confirm or kill the buried-die design rule.

## Design (F68's, stack changed)

- **Stack:** `gates/f71/dry/depth.py` `s2_n(11)`: S2 with 11 core dies (12 dies), operator `op-n11` (captured 4 Dec).
- **Fit:** field model (`GaussianField`, energy 0.9999) on G109's 12 train programs rebuilt on the 12-die stack
  (G109's recipe, seed `mc.SEED`).
- **Test cases:** 6 fresh programs (below) with F46's recipe (`workload_powers`, `case_set`), fresh case seed.
- **Evaluation:** `layout2.evaluate` unchanged: 100 random layouts per k = 1, 2, 4, 8, 4 noise replicates, fresh
  layout seed; scores `cert`, `hot_dist`, `hot_min`, `cover`, `random`; Harrell's c over same-k pairs.

## Proposed bars (F68's, unchanged; to be confirmed or tightened by independent checks)

| Rule | Condition |
|---|---|
| Precondition | at k = 1 and 2: rel spread >= 0.20 and abs >= 0.05 K; else INCONCLUSIVE |
| Pooled | `cert` c >= 0.70 |
| Margins | `cert` - `hot_dist` >= 0.05, `cert` - `cover` >= 0.05, `cert` - `hot_min` >= 0.03 |
| Every k | `cert` c >= 0.60 |

Forecast before the rehearsal (superseded by "Rehearsal" below): cal 0.798 at 12 dies; F68 lost 0.048 from cal to fresh programs, so about 0.75 expected,
margin over `hot_min` about +0.09. A PASS is plausible, not assured.

## Fresh programs (fixed before any build)

- **Draw:** F51's order (`gates/f51/capture/select.py`, BEEBS 049ded9f, rng 5151; 51 candidates), continued after
  F68's draw (which ended at cnt): mergesort, duff, frac, fir, compress, dtoa, dijkstra, trio, nettle-arcfour,
  newlib-sqrt, stringsearch1, aha-compress, ... taken in order until **6** are eligible. No score, trace, power or
  temperature is looked at to choose.
- **Eligible:** F68's rules unchanged (F51's rules 1-3 plus the >= 1,000-cycle kernel loop floor).
- **Capture:** F51's pipeline unchanged (`capture/run.sh f72-v1`).

## Eligibility (4 Dec 2026; `capture/elig`, F51's `elig.sh`)

| Draw order | Builds | verify | loop (cycles) | Eligible |
|---|---|---|---|---|
| mergesort | yes | ok | 678,235 | **1** |
| duff | yes | ok | 1,057 | **2** |
| frac | yes | ok | 173,450 | **3** |
| fir | yes | ok | 35 | no (< 1,000) |
| compress | yes | ok | 4,430 | **4** |
| dtoa | no (`malloc_beebs` defined twice at link) | - | - | no |
| dijkstra | yes | ok | 805,975 | **5** |
| trio | no (`TRIO_FP_NAN` undeclared) | - | - | no |
| nettle-arcfour | yes | ok | 33,828 | **6** |

The 6: mergesort, duff, frac, compress, dijkstra, nettle-arcfour (newlib-sqrt, stringsearch1, aha-compress not
needed). Capture `gates/f51/capture/runs/f72-v1` scheduled (`capture/capture.log`).

## Spent data

G109's 20 programs (train, cal, test), F46's 5, F51's 5 and F68's 6 are all spent for this question; the 12-die
operator and G109's train/cal rows on it were used by F71's dry.

## Status

Done 4 Dec: registered (registration.md), sealed run INCONCLUSIVE (valid; every bar held, abs spread precondition missed);
see README.md. Earlier plan: eligibility, capture, runner, rehearsal, bars,
registration, sealed run.

## Rehearsal (4 Dec 2026; `run.py dry` -> `runs/dry/result.json`, log `dry.log`)

F68's 6 programs (spent by F68 at 9 dies, never seen on 12 dies or by the fit), F68's case and layout seeds, on the
12-die stack. Every integrity check held (s2_n(8) = S2; the 9-die recipe rebuilds G109's S2; F71's 12-die cal result
reproduced).

| | `cert` | `hot_dist` | `hot_min` | `cover` | `random` | k = 1 rel spread |
|---|---|---|---|---|---|---|
| F71, G109 cal programs | 0.798 | 0.683 | 0.660 | 0.602 | 0.479 | 0.38 |
| Rehearsal, F68's programs | **0.645** | 0.610 | 0.601 | 0.524 | 0.498 | **0.16** |
| F68 gated, same programs at 9 dies | 0.684 | 0.682 | 0.703 | 0.555 | 0.513 | 0.22 |

Verdict as registered bars would give: **INCONCLUSIVE** (precondition: k = 1 rel 0.16 < 0.20). Bar by bar:
missed: pooled 0.645 < 0.70, margin over `hot_dist` +0.035 < 0.05, k = 1 concordance 0.591 < 0.60; cleared:
margin over `hot_min` +0.044 >= 0.03 and over `cover` +0.121 >= 0.05. At 9 dies (F68) `cert` led neither distance rule. The cal programs overstate `cert` by 0.15 on programs outside G109. Forecast for F72's fresh programs:
INCONCLUSIVE or FAIL. Capture (scheduled, not started) cancelled pending the student's call.

Student (4 Dec): drop the design-rule direction but run F72 anyway. F72 runs for the record: capture `f72-v1`
relaunched, bars sent for an independent check.

## Bars check (4 Dec 2026)

Register after fixes, F68's bars unchanged (table "Proposed bars", exact). A second check was not available.

| Finding | Class | Done |
|---|---|---|
| Seal: `PINS_SHA` unset; pin runner, evaluator, imported code, both operators, all 6 captures; preflight captures (F51 `check.py`, timelines parse) | must fix | after capture |
| Single-run guard by directory contents only | must fix | `run.py`: gated creates `record/gated/started` exclusively before any read, kept on a crash |
| Rehearsal summary misstated which margins missed | must fix | "Rehearsal" corrected bar by bar |
| F71 check also had numpy's relative tolerance | optional | `rtol=0` |

To disclose at registration: forecast INCONCLUSIVE or FAIL (the pre-rehearsal 0.75 is superseded); the rehearsal
reused F68's spent programs and seeds; F72 is run for the record after the design-rule direction was dropped; F68 vs F72 changes programs,
seeds, depth and total power together, so the result applies to this stack and this 6-program draw; concordance is
descriptive (pairs share programs and noise; no p-value).
