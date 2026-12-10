# F71 draft: does stack depth make buried base-die sensors, and their layout, matter?

Written 4 Dec 2026 (owner: "yes" to a dry depth sweep after F68's FAIL), before any F71 number is computed. Dry only:
no registration is planned unless the kill rule below passes.

## Why

F64 (2 dies, G71) and F68 (9 dies, S2) both found no score that ranks buried-sensor layouts. Only two depths were ever
built; real HBM goes to 12-high. If base-die sensor value, layout spread and `cert`'s ranking all grow with depth, the
buried-die design rule may still hold for the deepest stacks. If they do not, it is settled and can be dropped.

## Design

- **Stacks.** S2 (`gates/g93/stacks.py` `s2`) with the number of DRAM core dies changed: 3, 5, 8, 11, giving 4, 6,
  9 and 12 dies with the base. Everything else is S2's: die thicknesses, ubump layers, lid, sink, base floorplan, 1.5 W
  per core die (so total power grows with depth, as it does in real stacks; ASSUMED per-die power constant). The
  8-core build must equal `stacks.s2` layer for layer and map for map (identity check).
- **Operator.** PACT conductance captured per depth at 500 um and 358.15 K, as `gates/g109/capture_op.py` (Docker).
- **Cases.** G109's S2 recipe (`gates/f46/build_cases.py`: `workload_powers`, `case_set`, seed `mc.SEED`) on G109's
  programs, train and cal rows only; 8 sensors on every die. Identity check: the 8-core cases equal G109's S2
  train+cal (`gates/f69/dry/out/s2_leak0.npz`) in T and readings.
- **Evaluation.** F68's `layout2.evaluate` unchanged (fit on train, 100 layouts per k = 1, 2, 4, 8 on cal, seed 268,
  4 noise replicates), per depth.

## Measures per depth

| Measure | From |
|---|---|
| Base sensor value: k = 0 error / median k = 8 random-layout error | `reference.k0`, `spread[8].median` |
| Layout spread at k = 1, 2 (rel, abs) | `spread` |
| `cert` pooled concordance and margins over `hot_dist`, `hot_min`, `cover` | `pooled` |

## Kill rule (fixed now)

The design rule is worth a new gate only if **all** hold:
1. Base sensor value grows with depth: the ratio rises from 4 to 12 dies, and at 12 dies k = 0 is at least 1.5x the
   median k = 8 error.
2. At 12 dies, `cert` pooled >= 0.75 and beats `hot_min` and `hot_dist` by >= 0.05 on cal. (Stricter than F68's bars:
   F68's cal dry passed at 0.732 and the fresh-program run fell to 0.684, so cal is optimistic by about 0.05.)
3. `cert`'s margin over `hot_min` rises with depth (12 dies above 4 dies).

Any rule failing: F71 ends as a dry-stage negative and I recommend dropping the design rule.

## Limits

- Development data (G109's train and cal programs, already used by F68's dry); a trend, not a test.
- One base floorplan and one per-die power; depth and total power change together.

Design checks: one population (same programs, seeds, noise and fit recipe at every depth); identity checks at 8
cores; stack parameters taken from `stacks.py`, not copied; run time sized from S2's measured capture; every depth
and k reported; no p-value.

## Results (4 Dec 2026; `dry/out/depth.json`, sha256 `3b24a635...`, log `dry/out/run.log`)

Identity checks held: `s2_n(8)` equals `stacks.build("s2")`, and the 9-die cases equal G109's S2 array for array
(`check_reproduces_g109`); the 9-die row reproduces F68's dry v2 (`cert` 0.732). Plumbing 0.005 K at every depth.

| Dies | k = 0 (K) | G109-style 8 sites (K) | Median random k = 8 (K) | Ratio k0 / k8 | rel spread k1 / k2 | `cert` | `hot_dist` | `hot_min` | `cover` | `random` |
|---|---|---|---|---|---|---|---|---|---|---|
| 4 | 0.203 | 0.207 | 0.165 | 1.23 | 0.18 / 0.61 | 0.691 | 0.692 | 0.735 | 0.530 | 0.469 |
| 6 | 0.300 | 0.284 | 0.194 | 1.54 | 0.37 / 0.60 | 0.745 | 0.688 | 0.735 | 0.561 | 0.476 |
| 9 | 0.250 | 0.247 | 0.152 | 1.64 | 0.35 / 0.52 | 0.732 | 0.629 | 0.672 | 0.558 | 0.475 |
| 12 | 0.290 | 0.284 | 0.171 | 1.70 | 0.38 / 0.46 | 0.798 | 0.683 | 0.660 | 0.602 | 0.479 |

`cert` per k (1 / 2 / 4 / 8): 4 dies 0.60 / 0.67 / 0.74 / 0.75; 6 dies 0.68 / 0.73 / 0.78 / 0.79; 9 dies 0.64 / 0.71 /
0.78 / 0.80; 12 dies 0.78 / 0.83 / 0.80 / 0.79.

| Kill rule | Needed | Got | Holds |
|---|---|---|---|
| 1. Base sensor value grows; >= 1.5 at 12 dies | ratio rises 4 -> 12 | 1.23 -> 1.54 -> 1.64 -> 1.70 | yes |
| 2. At 12 dies: `cert` >= 0.75, >= 0.05 over `hot_min` and `hot_dist` | 0.75 / +0.05 | 0.798 / +0.138 / +0.115 | yes |
| 3. Margin over `hot_min` rises with depth | 12 above 4 | -0.044, +0.010, +0.060, +0.138 | yes |

**All three rules hold: the design rule is worth a new gate on the 12-die stack.** At 4 dies `cert` is no better than distance to
the hotspot (as F64 found at 2); from 9 dies on it leads, and the lead grows. G109's evenly spread 8 sites are no
better than no base sensor at any depth (they sit away from the base hotspot), while a typical random 8-site layout
is 0.04-0.12 K better.

**Caveats.** Development data only (G109's cal programs; F68's dry used the same). At 9 dies the cal value (0.732)
fell to 0.684 on F68's fresh programs, so a fresh-program 12-die value could be about 0.75. Depth and total power
change together (1.5 W per core die).
