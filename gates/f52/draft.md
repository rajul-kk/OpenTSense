# F52 draft: power maps at the slow and fast process corners (unseen-corner chips, power side)

Proposed 27 Nov 2026 (owner: "run the gates for opentsense for all this", after the corner gap list). Not run.
Companion to F48, which tests the sensor side of an unseen corner (G106 chips differ by corner only).

## Question

Every power map in G109/G110 is computed at TT. A real part comes from somewhere in the process spread. Do G110's
estimators, trained and calibrated on TT maps, keep their error on chips whose power maps come from the SS or FF
corner?

## What exists

| Piece | Source | Value |
|---|---|---|
| Leakage at SS/FF | G103 (INCONCLUSIVE overall; IHP and ASAP7 LVT valid; RVT SS invalid by 4 unused cells) | ASAP7 FF/TT x0.75, SS/TT x1.39 of leakage; leakage is about 0.03% of Ibex compute-window power at TT (G81b README) |
| Dynamic power at SS/FF | none | OpenSTA with ASAP7's SS/FF NLDM Liberty on the same VCD windows (G100/G109 flow, `CORNER=` in `vcd_power.tcl`) |
| Sensors at corners | G106 (PASS), F48 (draft) | sensor side covered there |

## Expected shape of the effect (to be measured, not assumed)

At TT, ASAP7 RVT leakage is negligible, so a corner acts mainly through dynamic internal and switching power. If the
SS/TT and FF/TT ratios are close to uniform over instances, a corner is a global power scale on the CPU die. The gate
then reduces to a scale-shift stress test of the estimators (cheap, from G109's existing maps). If the ratio varies
with cell type (flops vs combinational vs clock buffers), the corner also changes the map's shape. That needs per-window
OpenSTA at the corner.

## Dry run (train/cal programs only, G84's pinned split)

1. OpenSTA at SS and FF on 2 train programs x 2 windows of `g81b/runs/g109-ibex-tt` (Docker, heavy, after F46's
   capture releases the slot). Report the total ratio, the ratio per OpenSTA group (Sequential, Combinational,
   Clock), and its spread over the 4 x 4 regions.
2. Timing at the corner: G99 closed the layout at TT (1,400 ps). Report the SS worst slack. Power is computed at the
   same clock at every corner (declared): an SS chip that misses timing would in practice run slower, which a later arm
   can model as a clock scale.
3. Decide the arm: uniform ratio (spread across regions within the dry noise) -> scale arm; else per-window corner maps
   for the scored windows.
4. Estimator scoring: G110's ridge and cross-die Bayes, trained/calibrated at TT, scored on corner-shifted case sets
   built through the same path (G84 `make_cases.py`, same stacks, split and sensors). Cost of one stack's case set
   measured in the dry run (A10).
5. Optional LVT arm: G103's LVT margins are much smaller (FF 3.08-3.37), so LVT at FF is where leakage stops being
   negligible.

## Dry step 1 done (27 Nov 2026): a corner is a uniform scale on this die

`dry/corners.sh` -> `dry/power-v1/` (OpenSTA, image in `image.txt`, Liberty hashes in `libs.txt`), summary by
`dry/summarise.py` -> `dry/summary-v1.json`. crc32 and nettle-aes, windows w005 and w015 (train), RVT.
Rerun as v2 (`dry/power-v2/`, `dry/summary-v2.json`, `dry/slack-v2/`) after review: v1 also loaded FF's newer SIMPLE
library (`..._250407`, OpenSTA warning STA-1140); `opentsense/power/vcd_power.tcl` and `dry/slack.tcl` now load one
file per cell family (the oldest date code, as TT and SS). Every number below is identical in v1 and v2.

| Check | Value (range over the 4 windows) |
|---|---|
| TT control vs G109's power file | total and every 4 x 4 region identical (rel. diff 0.0) |
| Liberty PVT (from the libs' nom_*) | TT 0.70 V 25 C; SS 0.63 V 100 C; FF 0.77 V 0 C |
| Total SS/TT | 0.789-0.789 (V^2 alone: 0.81) |
| Total FF/TT | 1.304-1.304 (V^2 alone: 1.21) |
| Per group SS/TT (Seq, Comb, Clock) | 0.789, 0.794, 0.784 |
| Per group FF/TT | 1.275, 1.314, 1.324 |
| Region ratio spread (max/min - 1) | SS 2.2-2.5%, FF 3.7-4.0% |
| Region share cosine to TT | SS 0.999998, FF 0.999993 |
| Leakage SS/TT, FF/TT | 13.8, 0.72 (SS is characterised at 100 C); leakage is 0.6% of total at SS |
| Wall time | 160 s for 12 OpenSTA runs plus the lib listing (`dry/power-v1/timing.json`) |

Step 3 decided: the map's shape does not move (cosine 0.99999), so the gated arm is a **scale arm**: CPU die power x
0.79 (SS) and x 1.30 (FF), from G109's existing maps; no corner OpenSTA per scored window is needed.

Catch for the scale arm: G84 builds the CPU block power as cpu_budget x dyn_W / median(train dyn_W). A corner that
scales every program alike cancels in that ratio, so the arm must scale the absolute budget (the chip's watts), not
dyn_W. Whether the estimators then see the corner depends on what they are calibrated on (absolute temperature rise
vs shape); that is the question the gated run answers.

Step 2 done (`dry/slack.sh` + `dry/slack.tcl` -> `dry/slack-v1/`, propagated clock, same Liberty set):

| Corner | Worst setup slack at 1,400 ps | Total negative slack | Worst hold slack |
|---|---|---|---|
| TT | +20 ps | 0 | +52 ps |
| SS | -658 ps | -925 ns | +78 ps |
| FF | +186 ps | 0 | +36 ps |

An SS part does not run at the TT clock: it needs about 2,060 ps (x1.47 the period). So the scale arm has two SS
variants: (a) same clock, power x 0.79 (declared non-physical, as in step 1); (b) clock slowed to 2,060 ps, where
dynamic power falls by a further 1/1.47 -> about x 0.54 of TT, and each program's run takes 1.47x longer. FF meets
timing with margin; at the same clock it is x 1.30.

## Realism

Commercial sign-off checks power and timing at several corners (and on-chip variation). This gate covers global
corners only: no within-die variation (the open ASAP7 models' Monte Carlo support is unchecked) and no RC corners
(whether ASAP7 in ORFS ships more than one is unchecked).

Lints to check in full at the dry-run design: A2 (corner Liberty files hashed and the TT control reproduces G109's
power exactly), A4/L23 (the same split and population on both sides), A15 (the same OpenSTA script), A26 (every
gated-only corner input loaded before registration), L110 (thresholds from cal only).
