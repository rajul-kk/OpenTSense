# F56 draft: glitch-inclusive power maps on the benchmark

Proposed 30 Nov 2026 (todo-gates F56; owner: "do all"). Builds on G96 (delay-aware power: glitch share Ibex 14.7%,
TPU 19.1%, per tile median 7.9% / 9.2%, max 79% / 73%), G109 (benchmark v2 case sets) and G110 (estimators).

## Question

Every benchmark map is zero-delay, so it leaves out glitch power, and G96 found that power is uneven across tiles.
Do G110's estimator errors and its primary contrasts change when the maps include glitch power?

## What exists

| Item | Where | Use |
|---|---|---|
| Per-tile zero-delay and delay-aware dynamic power, one window per design, 32 x 32 tiles on G99's layout | `gates/g96/runs/ibex-1400-a1/maps.npz`, `runs/tpu-800/maps.npz` (`zero`, `delay`, `tile_share`) | per-tile glitch factor delay / zero |
| Delay-aware flow (SDF converter, Icarus with delays, OpenSTA per window) | `gates/g96/run.sh`, `sim.py`, `delay_netlist.py` | arm B |
| Cost of one delay-aware window | TPU W1 31 min (simulation 29 min); Ibex k0 similar order | arm B budget |
| Benchmark case builder | `gates/g84/make_cases.py`, G109's spec (`g81b/runs/g109-ibex-tt`, L135) | both arms |

## Candidate designs (for the bar-setters)

- **A, per-tile factor (cheap, minutes).** G96's factor (delay / zero per 32 x 32 tile, tiles under 0.1% of power
  set to the design's window total) applied where the benchmark's maps live, then v2-g71 and v2-s2 rebuilt through
  G84's `make_cases` with G109's arguments and rescored by G110. Checked 30 Nov:
  - TPU: G96's TPU window is G100's W1 on the same G99 layout (maps correlate 1.000; W2 0.996, W3 0.987), so the
    factor applies tile for tile to G100's W1-W3 maps; the block budget grows by the W1 total, x1.236 (tiles x1.00 to
    x2.03).
  - Ibex: G109's CPU run groups its 4 x 4 regions on G99's ibex-1400 layout (built from G100's run), the layout G96
    ran (the instance-location files are identical), so G96's tiles pool 8 x 8 into those regions exactly: regional
    factors x1.006 to x1.706, total x1.172. Arm `total`: CPU budget x1.172 (`cpu_scale`), shape unchanged. Arm
    `regional`: also each region's toggles x its factor.
  Claim limited to "one window's glitch pattern applied to every window". Parity: G84's path rebuilds G109's
  sha256s; F56's path with every factor 1 gives equal arrays.
- **B, delay-aware windows (hours).** G96's flow on each test program (Ibex, G81b's 20 programs) and TPU W1-3, maps
  rebuilt from those windows. Ibex's regional timelines (4 x 4) would need delay-aware timelines, which G96's flow
  does not make; B is therefore a TPU-only arm unless the timeline step is rebuilt. Estimated 3 x 31 min TPU plus
  setup.
- Recommended: A gated, B not run (cost, and the timeline gap), stated in "Not claimed".

## Unseen data

G110's harness is deterministic on its fixed test split (L134). Arm A changes the inputs, so its scores are new,
but a dry run on the same split would reveal them. Dry runs use the cal split (or the train split's programs) only;
the gated run scores the test split once.

## Candidate decisions

- Contrast 1a (ridge_map vs field_model, peak) and 1b (ridge_map vs bayes_ref, pow_rel) on the logic die keep their
  verdict (holds / ties) on both stacks.
- The best estimator's peak error rises by at most a stated budget (for example 0.10 K) over G110's record.

## Prediction

Glitch power adds about 15% to dynamic power, unevenly; the field shape changes little at the thermal grid's
resolution (tiles are smaller than a thermal cell), so the ranking holds and absolute errors rise slightly.

## Not claimed

One window's per-tile glitch pattern stands for every window (arm A); full-swing toggle counting, as G96; TT only;
no delay-aware Ibex timelines.

## Dry run

`dry/glitch.py` (launched 30 Nov 05:10): parity, unit-factor check, arms `total` and `regional` on v2-g71 and v2-s2,
G110's four main estimators scored on the cal split only.
