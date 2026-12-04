# F50 draft: clock-gated power maps

Proposed 27 Nov 2026. Dry run started 27 Nov (owner: run it; it moves into Part 2, before the 15 Jan freeze).

## Why

The routed designs gate almost no clocks, so idle registers still burn clock-pin and clock-tree power. G100's TPU tile
idle window (W3) draws 66% of the dense window's power (12.90 vs 19.66 mW at 800 ps). Commercial silicon gates clocks
almost everywhere. So our power levels may understate how much power moves with the workload.

## What the dry run found first (train/cal programs only, G84's pinned split)

From `dry/baseline.py` (`dry/baseline-v1.json`) and the one-window smokes of `dry/gating.py`:

- **G109's CPU-die shape already excludes the clock.** G84/G109 build the Ibex map from G81b's per-region toggle
  counts, sampled at the falling clock edge, so clock nets never count. The block's power is scaled by the program's
  OpenSTA dynamic power (which includes the clock) and, within a program, by the toggle rate. So gating cannot change
  G109's spatial shape. It changes the power level per program and per window, and the idle level.
- **The clock is most of the power.** Over the 16 train/cal programs, the Clock group is 28-35% of window power and
  Sequential internal power (mostly flop clock pins) another 32-40%. The idle program draws 0.71x the busy mean.
- **Ibex is not entirely ungated.** Its sleep clock gate covers the `clk_i` domain (944 flops: zero flop internal
  power in a sleep window). The register file (`clk_i_regs`, 994 flops) stays clocked in sleep (0.90 mW in idle w010).
- **Most flops do not change in a window.** crc32 w005: 1,598 of 1,938 flops never change over 1,000 cycles. Mean
  activity is 2.6% of cycles.
- **The shape metric baseline.** G109's toggle shares across the 16 programs: pairwise cosine median 0.985 (minimum
  0.85), first axis 79% of the variance. (The ~0.998 quoted earlier belongs to the ungated OpenSTA per-instance maps,
  not to G109's toggle shares: those maps give a pairwise cosine median of 0.997 in `dry/summary-v2.json`.)

## Parts

- **(a) Emulated gating (CPU, running).** Per window, from the kept VCD and OpenSTA's per-instance power
  (`dry/gating.py`):
  - each flop's activity a = cycles in which its output changes / cycles;
  - clock-pin power per (cell type, clock domain) = the median internal power of that group's flops that never
    change in the window (fit intercept only as a fallback), capped at each flop's own internal power;
  - arm `flop`: ideal per-cycle, per-flop gating, saving P_clk (1 - a); the clock tree as routed;
  - arm `tree`: plus each clock-tree cell's power scaled by the mean activity of the flops below it.
  The two arms bracket per-cycle gating. Neither counts the gate cells' own power. A per-window rule (gate only flops
  that never change in the window) was rejected: a real gate works per cycle, so that rule would miss most of the
  saving.
  Smokes: crc32 w005 6.66 mW -> 4.53 (`flop`) -> 2.61 mW (`tree`); idle w010 1.68 -> 0.79 -> 0.02 mW.
  Reported per program: gated power level and its spread across programs (G109's 1.25x), idle/busy ratio, the
  within-program window variation, and the gated per-instance 4 x 4 maps against G109's toggle shares (how far the
  shortcut "shape = data toggles" is from the gated OpenSTA shape).
- **Estimator effect.** Rebuild G109-style case sets with the gated levels (same path, `g84/make_cases.py`, same
  split and sensors) and score G110's ridge and Bayes on gated vs ungated cases. One stack's build cost is measured
  first (A10).
- **(b) Real gating (heavy).** Only if (a) moves the level spread or the estimator error beyond the dry noise floor.
  Insert integrated clock-gate cells (ASAP7 RVT ships `ICGx8DC`, which G103 characterised at SS; IHP sg13g2 has one,
  as `opentsense/power/leaklib.py` parses `clock_gating_integrated_cell`), re-route, rerun G100's windows, and
  compare with (a). Real gating groups flops by enable (the netlist's `$_DFFE_` flops carry Yosys's enable marks),
  so it falls between the two arms.

## Dry results, part (a) (27 Nov 2026)

Method as built (v2, after a code review that replaced the per-window tree rule above): the clock walk stops at the
sleep gate (AND2 `_22114_`), so the gated domain (944 flops) has its own duty g = toggles of the gate's output / 2 /
cycles; P_on per (cell type, domain) = idle median / g; arm `flop` saves P_on (g - a) per flop; arm `tree` scales each
clock cell's internal + switching power by (1 - u/g), with u the exact per-cycle union of activity below the cell.
339 windows, 16 train/cal programs (`dry/gating-v2.jsonl`, `dry/summarise.py` -> `dry/summary-v2.json`). Noise floor
= gap between the first and second halves of each program's windows.

| Metric | Ungated | `flop` | `tree` | Floor (ungated / flop / tree) |
|---|---|---|---|---|
| Busy-program power spread (max/min) | 1.25 | 1.40 | 1.87 | 0.015 / 0.028 / 0.092 |
| Idle / busy mean | 0.71 | 0.70 | 0.67 | 0.076 / 0.087 / 0.113 |
| Within-program window CV (median) | 0.022 | 0.036 | 0.066 | 0.003 / 0.007 / 0.017 |
| Map pairwise cosine (median, min) | 0.997, 0.975 | 0.994, 0.963 | 0.990, 0.916 | 0.000 / 0.000 / 0.000 |
| First axis share | 0.66 | 0.69 | 0.75 | 0.017 / 0.023 / 0.000 |
| Cosine to G109's toggle share (range over programs) | 0.87-0.90 | 0.91-0.94 | 0.94-0.97 | - |

Reading: gating moves the power level per program well beyond the floor (spread 1.25 -> 1.40-1.87) and doubles to
triples the within-program variation; it barely moves the map shape or the idle/busy ratio (within the floor).
G109's toggle-share shortcut sits closer to the gated OpenSTA shape than to the ungated one.

Estimator step (`dry/estimators.py` -> `dry/est-v1/summary.json`): G110's within-train grouped 5-fold CV, seeds
0-2, mean over train programs on the primary die; value = seed mean (seed SD). CV cost 920-1,000 s per arm on g71,
240-280 s on S2; builds 32-98 s.

| Stack | Estimator | Peak error K: ungated | flop | tree | Power rel. error: ungated | flop | tree |
|---|---|---|---|---|---|---|---|
| g71 | ridge_map | 0.184 (0.010) | 0.158 (0.011) | 0.131 (0.011) | 0.122 (0.004) | 0.110 (0.005) | 0.096 (0.005) |
| g71 | field_model | 0.178 (0.016) | 0.151 (0.017) | 0.133 (0.008) | - | - | - |
| g71 | bayes_ref | 2.04 (0.015) | 2.05 (0.014) | 2.07 (0.014) | 0.130 (0.003) | 0.120 (0.004) | 0.111 (0.005) |
| g71 | average | 4.90 (0.002) | 4.83 (0.040) | 5.02 (0.108) | 0.256 (0.006) | 0.273 (0.006) | 0.334 (0.008) |
| S2 | ridge_map | 0.171 (0.013) | 0.156 (0.006) | 0.144 (0.003) | 0.041 (0.002) | 0.037 (0.002) | 0.032 (0.000) |
| S2 | field_model | 0.143 (0.004) | 0.137 (0.008) | 0.134 (0.007) | - | - | - |
| S2 | bayes_ref | 0.365 (0.006) | 0.357 (0.003) | 0.345 (0.005) | 0.042 (0.003) | 0.038 (0.002) | 0.034 (0.001) |
| S2 | average | 2.62 (0.056) | 2.80 (0.032) | 3.83 (0.071) | 0.266 (0.006) | 0.281 (0.006) | 0.338 (0.008) |

Reading: gating does not hurt the learned estimators; it helps them (g71 ridge peak error 0.184 -> 0.131 K, power
error 0.122 -> 0.096), while the workload-blind `average` baseline gets worse (power error 0.256 -> 0.334). A
plausible cause (unverified): gating widens the spread of power across programs, so the workload signal grows
against fixed sensor noise. (Superseded, 27 Nov: these arms keep G84's budget, so the train-median program draws the
same watts in every arm; and on test the improvement did not appear, see `README.md`.)
`field_model` has no power output (NaN in the summary). Control: the ungated rebuild
matches G109's `runs/gated/{g71,s2}.npz` to 5e-14 K in every reading (no array missing or reshaped), but not byte for
byte. Two rebuilds of the same set differ by the same 5e-14 K in `readings` only, with T and P identical
(`dry/builder_check-v1.json`), so the difference is run-to-run float noise in the build (multi-threaded BLAS is the
likely cause, unverified), not a builder change. Scored on cal, the rebuilt and G109's sets agree to 2.7e-15
(`dry/control_cal-v1.json`). Declared as a numerical control, not an A15 byte match.

## Realism

Gating is standard in commercial flows: synthesis inserts it automatically, and power sign-off counts it. Part (b)
is the realistic version. Part (a) brackets it: `flop` assumes perfect per-flop gating with the tree untouched,
`tree` a gate at every clock leaf.

Lints checked at the dry-run design: A2 (gated maps sum to the gated total; placed instances only, matching OpenSTA's
design total to 1e-9 W on crc32 w005), A4/L23 (train/cal only; `gating.py` refuses other programs), A10 (6.7 s and
0.09 GB per window measured before launch), A15 (the same OpenSTA per-instance files as G109), A16/A17 (one JSON line
per window; resumes), L110 (thresholds from the dry run only).
