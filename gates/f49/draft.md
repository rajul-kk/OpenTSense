# F49 draft: memory-on-logic with real DRAM traffic

Proposed 27 Nov 2026. Not run; no dry run yet. Bars come from a dry run on train/cal programs, then the owner fixes them.

## Question

G109's S2 stack (HBM-like: 8 DRAM core dies over a base die) uses seeded synthetic DRAM-die maps (`gates/g93/stacks.py`
`hbm_maps`, `dram.die_map(..., seed=i)`, "ASSUMED split"). G81f already has workload-driven DRAM power, from Embench on
Ibex through an H1 cache, an open-page LPDDR4 controller, and an energy model within 3.4e-4 of DRAMPower (findings.md
rows 18-19). Questions:

- (a) With real per-window, per-bank DRAM energy on the DRAM dies and the real Ibex windows on the logic die below,
  do the DRAM dies add a moving thermal component? Measured as peak displacement within a program, weighted by
  how much cooler the old peak site gets, because an argmax on a flat field jumps without meaning.
- (b) Do G110's estimators (ridge, cross-die Bayes) keep their error on the buried DRAM dies when the DRAM maps come
  from traffic instead of seeds?

## What is real and what is assumed

| Part | Real? | Source |
|---|---|---|
| Logic-die activity and power | Yes: gate-level, Verilator VCD into OpenSTA, routed ASAP7 Ibex | G109 `ibex-tt` |
| DRAM traffic (commands, banks, row hits) | Yes, for this core and cache: the program's real misses through a modelled controller | G81f |
| DRAM energy per command | Model: within 3.4e-4 of DRAMPower, which itself derives from JEDEC/vendor IDD currents (not silicon measurement) | G81e/G81f |
| DRAM standard | LPDDR4 (what G81e calibrated); HBM timing and currents would need a DRAMPower HBM spec (support to be checked) | open |
| Where a bank's power sits on the die | **Assumed** bank floorplan (no open DRAM layout exists) | declared |
| Stack geometry | S2 layers (G93), thicknesses partly ASSUMED in `stacks.py` | G93 |

## Dry step 0 (27 Nov, train/cal only; `dry/coverage.py`, output `dry/coverage-v1.json`)

- **Time alignment holds.** G81f's windows and G109's TT timeline rows are both 1,000 CPU cycles and their counts
  match in 15 of 16 programs. tarfind has one extra G81f window, the controller's backlog past the program's end
  (G81e step 2 gives it its own window by design); drop it.
- **Most programs barely use DRAM behind the H1 cache.** The dynamic share of DRAM energy (seed 0) is under 1% in 9
  of 16 programs (13 to 102 transactions per program), 6-13% in 4 (huffbench, picojpeg, sglib-combined, wikisort,
  tarfind), and about 50% only in nettle-aes, nettle-sha256 and xgboost (14,693-85,064 transactions).
- **Window-to-window variation of total DRAM power is about the same everywhere** (CV 0.244-0.252 in the low-traffic
  programs, idle 0.2445), so it is the refresh schedule, not the workload. Only nettle-sha256 (0.42) and huffbench
  (0.36) rise above it.
- **Consequence for (a):** on Embench with H1, a moving component from DRAM traffic can only come from 3 programs (and
  partly 5 more). For the rest, the DRAM dies carry background plus refresh. That is itself the realistic answer:
  small embedded working sets do not drive DRAM. A stress arm with H0 (no cache, G81e's other hierarchy) would show
  the traffic-bound case and must be labelled as such.
- **Still to settle before any solve:** per-bank, per-window energy (G81e step 2 computes `dyn_bank` per window but
  keeps only whole-program shares; a rerun is about 13 s per program); and the power scale. G81f is one LPDDR4 x16
  channel at tens of mW, while S2's DRAM dies are 1.5 W each (ASSUMED). Scaling to 1.5 W keeps only the shape, so
  the scale is a declared assumption and an owner decision.

## Option B (owner, 27 Nov): S2's budget, real shape

The owner chose to keep S2's 1.5 W per DRAM die and take only the shape and the variation from G81f's traffic, so
the comparison with G109's seeded maps is at matched watts (A27).

### Dry step 1 (`dry/banks.py` -> `dry/banks-v3/`)

G81f's chain (G81e step-1 request traces -> H1 -> LPDDR4 controller -> G81f's refitted energy model), rerun with the
same package functions, keeping per-window, per-bank energy (8 banks + IO). Choices:
- CPU clock 1,400 ps (G109's TT clock), so each 1,000-cycle window lasts as long as G109's; G81f ran at 1 GHz.
- Each DRAM die d gets its own controller schedule (seed d+1: G81e's bank-hash salt and refresh phase): eight
  pseudo-channels carrying the same program's traffic. Declared assumption.
- Control: at 1 GHz, seeds 0-5 reproduce G81f's stored per-window total and dynamic energy exactly (max relative
  difference 0, every program, `banks-v3/*.json` `control_max_rel`).
- Windows kept = G109's timeline rows (all 16 programs match); the controller backlog past a program's end is at most
  0.01% of its energy (tarfind; `backlog_energy_share`).
Cost: 4 min for 16 programs (xgboost 114 s).

### Dry step 2 (`dry/estimators.py` -> `dry/est-v2/`; tables in `est-v2/tables.txt`, watts in `est-v2/watts.txt`)

S2 case sets from `g84/make_cases.py` with its new optional `dram_dir` (default off: the seeded set rebuilds
byte-identical to G109's S2, sha `f5e8caf0…`, and its T and P equal G109's). Real maps: each die's segment energy on
`power.dram.layout`'s 8 banks (the seeded maps use 16) and IO strip, on the die footprint (22 x 22 of the 30 x 30
grid), one factor putting the train-median program's mean die power at 1.5 W. Arms: `seeded`, `real`, and
`shuffled` (each train/cal program's DRAM energies moved to another, a seeded derangement). Test programs keep the
seeded maps and are not scored. G110's within-train grouped 5-fold CV, seeds 0-2, mean over train programs.

Two bugs of mine voided the first attempt (logs kept: `est-v1-fail.log`, a 16-bank layout against 8 banks of
energy; `est-v1-offdie.log`, real maps laid over the whole grid including the air margin, so dies drew 0.75 W). The
fixed builder places the maps on the footprint, and the script now stops unless every arm's train-median DRAM die is
1.5 W (all three: 1.50 W).

| Estimator, metric (mean over the 8 DRAM dies [range]) | seeded | real | shuffled | real / seeded per die |
|---|---|---|---|---|
| ridge_map peak error (K) | 0.089 [0.033-0.152] | 0.245 [0.136-0.361] | 0.232 [0.146-0.300] | 2.0-5.2 |
| ridge_map power rel. error | 0.061 [0.053-0.073] | 0.281 [0.261-0.295] | 0.251 [0.237-0.282] | 3.9-5.4 |
| bayes_ref peak error (K) | 0.157 [0.026-0.318] | 0.356 [0.186-0.446] | 0.291 [0.179-0.371] | 1.4-7.1 |
| bayes_ref power rel. error | 0.064 [0.051-0.084] | 0.264 [0.253-0.274] | 0.239 [0.223-0.274] | 3.1-5.3 |
| field_model peak error (K) | 0.081 [0.026-0.143] | 0.240 [0.132-0.304] | 0.207 [0.135-0.285] | 2.1-6.0 |

Seed SD (the floor, `tables.txt`): on `real`, ridge_map at most 0.018 K peak and 0.022 power, bayes_ref at most
0.040 K; on `shuffled` up to 0.047 K. Base die:
ridge peak 0.171 -> 0.491 K, power 0.041 -> 0.081.

Reading:
- **Real traffic makes the DRAM dies much harder: errors rise 2-7x.** The cause in the data (`watts.txt`): at
  matched median watts, 13 of 16 programs sit at 1.44-1.71 W per die, but nettle-aes, nettle-sha256 and xgboost
  draw 2.57-2.91 W. Grouped CV leaves those programs out, so estimators trained on the rest must extrapolate to
  nearly twice the power. The seeded maps vary only by a uniform +-15% per case, with no program structure.
- **The shuffle control fails to fail:** shuffled errors are about the same as real (slightly lower). So the CPU
  program a DRAM map is paired with does not help the estimators; what matters is the spread of DRAM power across
  programs. That fits the design: each DRAM die has its own sensors.
- **(a) Moving component: small for the typical program.** The median program's summed peak displacement is 0-2
  cells per DRAM die on `real` and `shuffled`, 0-4 on `seeded` (`moving` in `summary.json`). The worst program moves
  more on real maps (46-102 cells per die, against 3-76 seeded), so a few programs do shift the DRAM hot spot.

## Design notes

- Same program split as G109 (train / cal / test), and the same normalisation programs. No test program is read
  before the gated run.
- Time alignment: the G81f windows and G109's G81b windows must cover the same program phase. Check first, as a
  dry-run integrity item.
- A can-fail control: shuffle the DRAM maps across programs. If (b) does not change, the DRAM dies were too weakly
  coupled to matter, and that becomes the answer.

Lints to check in full at the dry-run design: A2 (inventory of the G81f energy files against DRAMPower), A10 (cost of
one stack solve per window), A15 (the same solver path as G109), L23/A4 (one population table).
