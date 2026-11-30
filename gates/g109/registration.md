# G109 registration: benchmark v2 case set (integrity gate)

Written **23 Nov 2026**, after the dry build (`draft.md`, "Dry build on TT activity") and before the gated build. The
design decisions D1-D8 are made under the owner's delegation of 23 Nov ("do the rest and finsh the task graph
without me having to prompt you"; decisions row 17 in `../../../goals.md`). They are provisional until the protocol
freeze (15 Jan 2027).

## What is built

Three case sets from one command each, with the inputs fixed below and nothing else:

```
python gates/g84/make_cases.py --v2 gates/g109/runs/gated/<stack>.npz --cpu-run gates/g81b/runs/g109-ibex-tt --stack <stack>
```

| Stack | Role | Cases | Split |
|---|---|---|---|
| g71 (G84's 3D two-die stack) | seen stack | 400 | G84's pinned programs, 12/4/4 (240/80/80 cases) |
| S2 (G93, HBM-like) | seen stack | 400 | same pin |
| S4 (G93, 3-tier) | held-out `unseen-stack` | 400 | all test |

Every set builds on the same inputs:
- the G99 TT-layout activity (`record/ibex-tt/`);
- G100's TT TPU maps;
- normalisation from train programs only;
- G106-style per-die uniform sensors (8 per die), on powered silicon.
S3 is dropped (D4). Sensor-profile variants (G106 circuits) and the 4/16-sensor and keep-out layouts (D6) are
**not** in this gate. They are added as dated amendments before the freeze, each re-checked by the same bars.

## Bars (fixed now; `check.py`, unchanged after this file is queued)

1. **Inputs are the inventory (A2).** Every hashed input is unchanged on disk; the inputs include the pinned split,
   the TT activity record by sha, and (g71, S4) G100's TPU maps, whose totals are within 1e-3 of G100's record.
2. **Populations (L23).**
   - The split equals G84's pin, and normalisation uses exactly the train programs.
   - No G84 test program appears in train or cal.
   - S4 is all test / `unseen-stack`.
   - Each `.npz` matches the sha in its manifest.
3. **Regression (A15).** The v1 path rebuilds G84's case set to its recorded sha (`f5941ad7…`).
4. **Plumbing.** Each operator reproduces its PACT reference field within 0.01 K, PACT's printed rounding.

**PASS:** all bars hold on all three sets. **FAIL:** any bar misses. A failed build is fixed and re-registered,
never re-run as-is.

## Seen before registration and prediction

The dry build used the same inputs and code. All bars passed, after two fixes:
- bar 4's limit was corrected, because the reference fields are PACT's rounded output;
- the Task Q review fixes were applied (silicon crop, inventory inputs, S4 held-out check).
Dry shas: g71 `ad8dcd19…`, S2 `f5e8caf0…`, S4 `78c630bb…`.

**Prediction: PASS, with byte-identical shas to the dry build.** The build is deterministic (seed 84) and its inputs
are unchanged.

## What this gate does not claim

It claims nothing about any estimator. S4 cannot yet be scored by `bench/score.py`, which needs training cases;
G110 defines unseen-stack scoring. On S2 the DRAM dies are physically buried but carry only scaled nominal power, so
G110 reports per named die.

## Cost

About 2 min on the host (22-51 s per set), 1.5 GB peak (dry build).

## Lints

A2 (bar 1), A4 (one split source), A9, A14 (new `runs/gated/`, record copied), A15 (bar 3), A22 (grids, bins and the
silicon crop fixed before this file), A25, L23 (bar 2).
