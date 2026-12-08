# F55 draft: real SRAM power on cva6

Proposed 30 Nov 2026 (todo-gates F55; owner: "do all"). Builds on G52 (routed ASAP7 cva6, 5 workload VCDs) and G75
(cva6 power with OpenSTA; default vs real 2.14 at FF).

## Question

cva6's caches are ASAP7 `fakeram7` macros whose liberty power is a placeholder: in G75's per-instance report
(`gates/g75/runs/main/power/cva6_k0.txt`) every macro draws about 2.96 mW internal plus 0.13 mW leakage, the same
to three digits whatever the workload. How do cva6's tile power maps change when each macro's power comes from its
own access counts times a per-access energy, plus leakage, from an open SRAM model?

## What exists

| Item | Where |
|---|---|
| Routed cva6 (hierarchical odb, spef, sdc) | `../../_build/g52/asap7-cva6/results/...` |
| Workload VCDs w0-w4 (and `vcd_ic/`) | `../../_build/g52/sim/vcd/` |
| OpenSTA power flow, per-instance report | `gates/g75/cva6_power.tcl`, `gates/g75/runs/main/power/cva6_k*.txt` |
| Macro instances (icache data/tag, hpdcache data/dir) | the `ram_i` / `i_tc_sram_wrapper` lines in those reports |

Missing: an SRAM energy model. CACTI 7 (open source) is the plan's "CACTI-class" choice; not installed here. It
would be built in a container from its public source (owner's OK needed: new tool download and image).

## Method (proposed)

1. Per window, count each macro's reads and writes from its chip-enable and write-enable ports in the VCD (a VCD
   scan, no new simulation).
2. Per macro, CACTI 7 at its geometry (words x bits from the `fakeram7_<words>x<bits>` name), 22 nm (CACTI's
   smallest well-validated node), scaled to 7 nm by a stated factor (energy and leakage scaling from a published
   node-scaling source, ASSUMED and swept 0.5x / 2x).
3. Macro power = (reads x E_read + writes x E_write) / window time + leakage; replaces the fakeram line; tile maps
   rebuilt with G75's binning; compared with G75's maps (total, macro share, per-tile change, peak tile).

## Candidate decisions (for the bar-setters)

- Report-only (a realism correction) unless a downstream result uses cva6's maps: G110's unseen-design extension
  does (cva6 FF). A gate could ask whether G110's cva6 ranking holds with the corrected maps.

## Prediction

Real access energy at 7 nm is far below 2.96 mW per macro at cva6's clock for lightly used macros and close for busy
ones, so macro power falls and spreads by workload; tile peaks move off the cache blocks.

## Not claimed

CACTI's model at a scaled node, not ASAP7 SRAM silicon; no SRAM layout (fakeram footprints kept); FF corner as G75.

## Open for the owner

Building CACTI 7 in a new container (download of its public source). Without it, F55 can only bound the effect with
published per-access energies (stated per source), which the bar-setters may accept as a reported-only check.

## Tool status (30 Nov, owner's OK: "sure use it")

- Image `opentsense:f55-cacti` (sha256:fd704f27...), `docker/Dockerfile.f55`, `docker/build_f55.sh`: CACTI 7.0 at
  commit 1ffd8df (`git archive` sha256 af9756b9...), compiled with g++ 15.2 -O2 on `opentsense:g94a`; binary +
  tech files CHECKSUM b12e5112.... Two first attempts failed on Ubuntu's snapshot server (no certificates, then 503).
- CACTI's shipped `cache.cfg` runs (90 nm, as published). Hand-written configs that omit its trailing options crash
  (SIGFPE), so every F55 config is `dry/cacti_stock.cfg` with only the named lines changed.
- First probe, 22 nm, `"ram"`, 1 bank, no ECC, itrs-hp cells (cal only, not a result): 1 KB / 8 B words (fakeram
  128x64) 0.35 pJ read, 0.76 pJ write, 0.32 mW leakage; 2 KB / 32 B words (64x256) 1.9 pJ, 2.7 pJ, 0.72 mW.
  As `"cache"`, CACTI refuses blocks under 64 B; as `"ram"` it takes 4, 8 and 32 B (see the dry run below).
- Open for the bar-setters: the cell type (itrs-hp, itrs-lstp, itrs-lop) moves leakage most; the 22 -> 7 nm factor.

## Dry run (30 Nov; `dry/counts.py`, `dry/cacti_sweep.py`, `dry/power.py`; records in `dry/out/`)

Access counts from G75's own five windows (G52 `vcd_ic`, gate-level Icarus, 1,000 cycles at 910 ps; 999 rising
edges per macro clock; no X on any enable). k0-k3: icache data and tag macros read on 716-999 of 999 cycles, dcache
data/directory 104-209 reads and 0-8 writes. k4 (idle): one icache tag macro read every cycle, every other macro
idle.

CACTI 7 at 22 nm (12 runs, all rc 0; 25- and 28-bit macros modelled as 4-byte words, bit ratio reported). Access
time 0.07-0.43 ns for every cell type, inside the 0.91 ns clock. Read energy 0.09-2.2 pJ per access; leakage
itrs-hp 0.10-0.72 mW, itrs-lop 0.13-0.97 mW, itrs-lstp 0.0001-0.0006 mW per macro.

Sum of the 8 macros (mW), G75 fakeram vs CACTI x scale (energy and leakage scaled together):

| Window | G75 | hp x1 | hp x0.5 | hp x0.25 | lstp x1 | lop x1 |
|---|---|---|---|---|---|---|
| k0 | 24.70 | 5.97 | 2.98 | 1.49 | 3.95 | 5.67 |
| k1 | 24.69 | 5.45 | 2.72 | 1.36 | 3.38 | 5.33 |
| k2 | 24.71 | 5.98 | 2.99 | 1.49 | 3.96 | 5.67 |
| k3 | 24.72 | 5.39 | 2.69 | 1.35 | 3.29 | 5.28 |
| k4 | 24.68 | 2.61 | 1.30 | 0.65 | 0.16 | 3.46 |

- Macros are 28.7% (k0) to 32.9% (k4) of G75's cva6 total (86.0 / 75.1 mW). With CACTI, even unscaled itrs-hp at
  22 nm (the largest sum of the three cell types), the macro sum falls 4x to 9x, so cva6 total falls about 22-28%.
- Inside the cache blocks the split changes: the two icache data macros carry 1.5 mW dynamic each in k0, the tag and
  dcache macros 0.03-0.15 mW, where G75 gives all eight the same 3.09 mW.
- Not yet done: tile maps (G75's binning) and the G110 cva6 consequence. 22 -> 7 nm factor: DeepScaleTool
  (Sarangi and Baas 2021) tabulates it only in its spreadsheet, not in the paper; open for the bar-setters.

Tile maps (`dry/maps.py`, `dry/out/maps.json`): G109's own path (G75 report, `inst_loc.csv`, `pmaps.tile_map`,
32 x 32 tiles of 4.9 um on the 157 um die; 65 report lines without a location in every window, as in G109). Each
macro sits at one point, so G75's 3.09 mW lands in one tile: the peak tile is a macro tile in every window.

| Arm (k0 / k4) | cva6 total mW | macro share | peak tile uW | shape L1 vs G75 | corr vs G75 |
|---|---|---|---|---|---|
| G75 fakeram | 86.1 / 75.1 | 28.7% / 32.9% | 3,089 / 3,085 | 0 | 1 |
| hp x1 | 67.3 / 53.1 | 8.9% / 4.9% | 2,246 / 720 | 0.40 / 0.56 | 0.63 / 0.55 |
| hp x0.5 | 64.3 / 51.8 | 4.6% / 2.5% | 1,123 / 360 | 0.48 / 0.61 | 0.52 / 0.37 |
| hp x0.25 | 62.8 / 51.1 | 2.4% / 1.3% | 562 / 230 (not a macro) | 0.53 / 0.63 | 0.37 / 0.25 |
| lstp x1 | 65.3 / 50.6 | 6.0% / 0.3% | 1,732 / 230 (not a macro) | 0.45 / 0.65 | 0.53 / 0.15 |
| lop x1 | 67.0 / 53.9 | 8.5% / 6.4% | 1,983 / 976 | 0.41 / 0.53 | 0.65 / 0.62 |

k1-k3 sit with k0 (`maps.json`). G109 rescales the CPU block to a fixed power per case, so its cva6 cases see only
the shape change, and that change is large in every arm (L1 0.40-0.65 of a possible 2). This is the input to the
candidate gate: does G110's cva6 unseen-design verdict hold when G109's cva6 case set is rebuilt with these maps?
