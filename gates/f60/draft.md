# F60 draft: static IR drop with narrow-wire resistance (beyond ASAP7)

Proposed 30 Nov 2026. Builds on G97 (static IR on the routed ASAP7 Ibex and TPU, PDNSim, pinned ORFS image).

## Question

G97 found the worst tile squeeze (VDD drop + VSS rise in a tile holding >= 0.1% of the power) is 2.55 mV for Ibex
and 5.02 mV for the TPU, 0.36% and 0.72% of VDD, against its decision threshold of 2.5% (17.5 mV): the
nominal-VDD power maps stand. ASAP7's lower metals are cheap: M2 is 0.535 ohm/sq at 18 nm width, about 30 ohm/um
(`dry/layers.tcl` output below). Published 3 nm-class targets for the tightest lines are up to about 500 ohm/um
(Semiconductor Engineering, "Big Changes In Tiny Interconnects": a 12 nm subtractive Ru line below 500 ohm/um,
targeted at 3 nm), and via resistance grows as fast. Do G97's maps still stand if the lower metals and vias are
that resistive?

## Change

`ir_scaled.tcl` = G97's `ir.tcl` with the tech layers' resistance multiplied before PDNSim runs (odb
`dbTechLayer::setResistance`): K_LOW on M1-M3 and V1-V3, K_MID = sqrt(K_LOW) on M4-M7 and V4-V7, M8-M9 and V8-V9
unchanged (the thick top layers scale least). V0 carries no resistance in this tech. Arms K_LOW = 3, 10, 30
(about 90, 300, 900 ohm/um on M2: well below, below and above the 3 nm target; the via multipliers are ASSUMED). Scored by `evaluate.py` (G97's per-window scoring reused)
(decision rule, validity checks, maps) on each factor's run directory. Every window of both designs (Ibex k0-k4,
TPU W1-W3), the same VCDs as G97.

Static IR is linear in the resistances at fixed currents, so a uniform factor would only scale G97's numbers; the
non-uniform split is the experiment. Power density: G97's blocks are 76.7 / 97.4 um; G84 tiles them to 1.07 /
6.94 W/mm^2. As in G106, the squeeze at G84's density is reported as the squeeze times G84's density over G97's
(1.57 Ibex; 3.35 / 3.28 / 3.06 TPU W1-W3; ASSUMED proportional, linear network).

## Dry run (done, 30 Nov)

Factor 1 only, since IR is deterministic: any scaled dry number would be the gated number. `run.sh` at K_LOW = 1
reproduces G97 byte for byte (sha256 of `v_VDD_FULL.csv` and `v_VSS_FULL.csv`: Ibex k1, TPU W1). Cost: 40 s per
Ibex window, 70 s per TPU window, one 2 GB container; the full run is 3 factors x 8 windows, about 12 min.

Layer resistances read from the layout (ohm/sq; cuts ohm per cut): M1 1.268, M2 0.535, M3 0.563, M4 0.433,
M5 0.456, M6 0.380, M7 0.400, M8 0.338, M9 0.356; V1-V3 17.2, V4-V5 11.8, V6-V7 8.2, V8-V9 6.3.

## Prediction

Upper bound K_LOW x G97 (if all drop sat in the lower layers); below that because the straps are partly unscaled.
At K_LOW 10: Ibex below 25 mV, TPU below 50 mV native; the TPU at G84's density likely crosses 2.5% even at
K_LOW 3 (G97's 5.02 mV x 3.35 = 16.8 mV already at factor 1).

## Lints checked

A4 (one population: the same layouts, VCDs and evaluator in every arm), L110 (factors and the layer split fixed
before any scaled number), L54 (a failed PDNSim run is a failure, not a missing value: G97's validity checks per
window), A31 (G97's aggregation: worst tile squeeze over windows, FULL source).

## Not claimed

Not a 2 nm PDN: the ASAP7 grid geometry (strap pitch, widths, via counts) is unchanged and only resistances move;
real narrow-pitch grids are redesigned (more straps, backside power: F59). Static only; resistance at the tech
file's temperature; no feedback into power or timing.
