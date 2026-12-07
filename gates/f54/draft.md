# F54 draft: floorplan and scale realism on the benchmark's CPU die

Proposed 30 Nov 2026 (todo-gates F54, with F58 folded in; owner: "do all"). Builds on G99 / G100 (Ibex closed at TT,
1,400 ps, 76.7 um core), G109 (benchmark v2 case sets, CPU run `g81b/runs/g109-ibex-tt`) and G110 (estimators).

## Question

Every benchmark CPU die stretches one Ibex core's 4 x 4 regional activity over a 1 mm block and scales it to G71's
1.07 W budget. A real CPU die at this scale holds many cores at their own power. Do G110's estimator errors and its
ranking hold when the CPU block is a floorplan of real-scale Ibex cores at their own TT power?

## What exists (no new physical design)

| Item | Where | Use |
|---|---|---|
| Per-instance OpenSTA power, every program x 20 windows (the benchmark's 20 segments), G99's TT layout | `gates/g81b/runs/g109-ibex-tt/<prog>/power/wNNN.txt` | per-core power and map (F58) |
| Instance locations on that layout (die 76.726 um square; identical to G96's) | `gates/g100/runs/ibex-1400/power/ibex_loc.csv` | re-binning |
| Case builder, solver, split, sensors, noise | `gates/g84/make_cases.py` (G109's arguments) | reused; the CPU power assembly is new |

Measured here (30 Nov, `Total` lines of the reports): per-program mean window power 5.66 to 7.06 mW, windows within a
program 5.3 to 7.3 mW; idle windows 1.7 to 6.9 mW. The reports carry the simulation's 900 ps activity rate against the
1,400 ps SDC clock (OpenSTA warns), so dynamic power at TT's own clock is x900/1400, about 3.6 to 4.5 mW per core
(G100's own TT-clock windows, `record/ibex-1400/maps.npz`: kernels k0-k3 4.39 to 4.82 mW, sleep kernel k4 1.69 mW;
consistent). One core at that power is 0.6 to 0.8 W/mm^2; G109's stretched CPU
block is 1.07 W/mm^2 with regional shares from 0.4% to 11% (a x27 spread across the block). On G71's 50 um thermal
grid a core is 1.5 x 1.5 cells; on S2's 500 um grid the whole 1 mm block is 2 x 2 cells.

## Candidate design (for the bar-setters)

- **Stack: G71 gated** (50 um cells resolve cores); S2 reported only (its grid cannot see a floorplan).
- **Block:** 13 x 13 Ibex cores at 76.7 um pitch (997 um, G109's 1 mm block), no gaps; the rest of the die dark at
  G84's 0.05 W/mm^2. No SRAM or uncore blocks (their power is F55's; an assumed density would be invented data).
- **Activity (gated arm, SPMD):** G84's cases unchanged in program, segment and split: in case (p, s) every core runs
  program p, core k at window (s + o_k) mod 20 with seeded offsets o_k; a seeded share q of cores (q from a stated
  set, e.g. 0.25) runs idle windows instead. Groups, splits and the bootstrap stay G110's (group = program).
- **Per-core power:** each window's own total, dynamic x 900/1400, leakage as reported; no budget scaling.
- **Per-core map:** arm `uniform` (core power spread over its 76.7 um square) and arm `instance` (F58: the window's
  per-instance power re-binned onto the 50 um grid at real coordinates). Gated: one of them, the other reported.
- **Reported arm `mixed`:** cores draw programs independently from the case's split (MPMD).
- **TPU die:** unchanged (G109's), stated: it has the same stretched-scale issue, not addressed here.
- **Scoring:** G110's full estimator set fitted on F54's train split and scored once on its test split; parity: the
  builder with the stretched CPU assembly switched back on must rebuild G109's g71 sha256 (ad8dcd19...).

## Unseen data

New case set, so the test split is unseen; dry runs score cal only (L134).

## Candidate decisions

- Contrast 1a (ridge_map vs field_model, peak) and 1b (ridge_map vs bayes_ref, pow_rel) on the buried die keep G110's
  verdict, or a stated change is the finding.
- Field model beats the average (CI below 0) on peak error.
- The best estimator's peak error stays within a stated budget of G110's g71 record, or falls (a flatter field).

## Prediction

The floorplan field is much flatter than the stretched one (core-to-core power differs by about 20%, not x27), so
every estimator's peak error falls, the field model's margin over the average shrinks, and contrast 1a may tie.

## Not claimed

No SRAM, uncore or interconnect power; one core design; TT; activity offsets and idle share are a stated model, not a
measured multi-core schedule; TPU die unchanged.

## Dry run (30 Nov; cal split only; `dry/parse.py`, `dry/floorplan.py`, record `dry/out/floorplan.json`)

How it was built. The solve is linear, so each floorplan case is G109's case plus the field of the power change:
dP = floorplan block - G109's stretched block on `bot` (dark power and TPU die unchanged); T' = T + solve(dP);
readings' = readings + dT at G109's sensors (G109's sensor noise kept exactly); `bot` power bins += bins of dP. The
stretched block is rebuilt with G84's formula first and must reproduce G109's stored `bot` bins.

- Parse: 419 windows (19 programs x 20, idle 39); per-window maps cover the report total within 2e-6 (map / total
  0.999998 to 1.000001); unplaced rows 0.007% to 2.9% of the total (hierarchical subtotals); totals 1.68 to 7.33 mW
  at the 900 ps activity rate.
- Reconstruction: G84's stretched block rebuilt to 1.4e-8 W of G109's stored bins (G109's block 0 to 1.61 W per case).
- Floorplan as drafted: 13 x 13 cores (997.4 um), idle share 0.25, seed 54. Block power 0.458 to 0.719 W per case
  (no budget scaling). `bot` peak rise 30.4 to 50.0 K (G109: 25.7 to 60.7 K; the TPU die and dark power stay).

Cal-split `bot` scores (mean group median, G110's harness, four estimators):

| Case set | field_model peak K | ridge_map peak K | ridge - field | ridge - bayes_ref pow_rel | average peak K | bayes_ref peak K |
|---|---|---|---|---|---|---|
| G109 (stretched) | 0.139 | 0.152 | +0.013 | -0.0060 | 4.91 | 2.13 |
| floorplan `uniform` | 0.065 | 0.064 | -0.001 | -0.0009 | 5.01 | 1.45 |
| floorplan `instance` | 0.063 | 0.063 | -0.0004 | -0.0013 | 5.01 | 1.52 |

Peak errors halve. The two map arms differ by under 0.002 K (a core is 1.5 x 1.5 cells, so its inner map is not
resolved). The 1b margin on cal shrinks from -0.0060 to about -0.001, under G110's 3 x floor SD (0.00167).
Cost: 173 s (`uniform`) and 94 s more (`instance`) for build plus four-estimator score; the full set is about 5 min
per arm. The `mixed` (MPMD) arm was not built.
