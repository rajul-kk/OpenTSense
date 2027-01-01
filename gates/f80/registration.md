# F80 registration: runaway margin for power that switches on and off, LVT ibex

Written 1 Jan 2027, after the dry run and before the gated run.

- **Question.** Ported onto OpenTSense's own thermal network, does open3d-thermal's periodic runaway proof
  (`gates/a32_range_proof`, bar B2, PASS 25 Dec 2026) prove a leakage scale close to the simulated runaway scale for
  square-wave power on G95's ASAP7 LVT ibex at the 358.15 K hot case, and does it hold when the time step halves?
- **The change.** `gates/f80/dry/periodic.py`: implicit Euler on `thermal/network.py`'s conductance matrix with each node's
  heat capacity (`cv` of its material times the cell volume; interface and sink-film nodes hold none), leakage taken at
  the end of each step as the lowest solution. A scale is safe when one whole period lowers a checked field everywhere,
  and runaway when the simulation from a field at or below the periodic state passes 1000 K; anything else is open and
  counts as neither. The case is G95's per-instance power through `gates/f79/range_proof.py` `load`. On-time power is
  `dyn x steps / on`, so the average equals `dyn` for every duty.
- **Rows.** Windows k0, k2, k3; periods 0.01 and 0.1 s; duty 0.5 and 0.25; 40 and 80 steps per period: 24 rows.
  Each row bisects in the leakage scale between the steady peak-power limit and 1.1 x the steady average-power limit,
  to 0.5%; every probe simulates for at least 120 periods and at least 1.2 s.
- **Bars (owner, 1 January 2027).**
  1. In every row the proven scale is at least 75% of the smallest proven runaway scale.
  2. In every (window, period, duty), the proven scale at 80 steps is within 5% of the one at 40 steps.

  PASS needs both. Verdict from `python -B gates/f80/evaluate.py runs/gated/periodic.json runs/gated/result.json`.
- **Validity (INVALID, not FAIL).** Every pin below matches before the run (`scripts/check_pins.py`), and the output
  records `pins_unchanged` true; the rows are exactly the 24 planned; every row has both a proven safe and a proven
  runaway scale; every proven scale lies between its steady peak-power and average-power limits (a periodic state needs
  a steady state at average power, since leakage is convex, so a proven scale above that limit means a wrong proof).
  A crash is INVALID. An INVALID run may be replaced once, after a dated amendment. A valid FAIL is not re-run.
- **Seen before registering.** All 8 rows on window k1 (`dry/periodic_v1.json`, 25 Dec, before the 120-period floor):
  proven at 97.9-99.6% of a proven runaway in 7 rows; the eighth (0.1 s, duty 0.5, 40 steps) read 72%, because a probe
  at 3.285 neither settled nor ran away within 12 periods and stopped the search. With the floor
  (`dry/settle_check.json`, k1, 0.1 s, 40 steps) that row reads 99.5% (3.2685 against 3.2848) and its duty 0.25 row
  99.6%; the proven scales did not move. The largest step change on k1 was 3.9% (0.1 s, duty 0.25). On k0, k2, k3 only
  the inputs were loaded and hashed, and their steady average-power limits are known from G95 (k0 4.50, k2 4.19,
  k3 4.44). No periodic result on k0, k2 or k3 was seen.
- **Prediction.** PASS. Bar 1 holds with every ratio at or above 0.98. Bar 2 is the one at risk: the 0.1 s, duty 0.25
  rows change by 3-5% between step counts; the others by at most 1%.
- **What it does not show.** The proof bounds the time-stepped model, not the step error; bar 2 measures the step
  dependence at two step counts. The safe check compares floats with a 1e-6 K margin and is not outward-rounded. One
  nominal chip per window, no range of chips. Leakage above the 125 C end of the tables continues the last slope. One
  on/off pattern per row, from a cold start.
- **Run plan and cost.** `python -B gates/f80/dry/periodic.py gates/f80/runs/gated/periodic.json k0,k2,k3 2` through the
  slot queue (medium, 3.6 GB). On k1 the 8 rows took 5.5 h of worker time (19,571 s; the one 0.1 s job rechecked with the longer settle took 1,244 s against
  1,051 s); 3 windows on 2 workers, about 9 h. Peak 3.6 GB for the parent and two workers (dry run).

## Pins (SHA-256 of the committed LF bytes; files under `../../_build` and the power tables as on disk)

| File | SHA-256 |
|---|---|
| `gates/f80/dry/periodic.py` | dbe3909c6bd4ff1d9ee5df7f1eb6a2b2bca151bebae1adbcd7987b5b55f7c59a |
| `gates/f80/evaluate.py` | 10b9fd97097eaa603775359a4deacfdd530c3a749c8b158ea5fb2efa21fc97bc |
| `gates/f79/range_proof.py` | 5989b70611c1a866ad81509e05c2810805e34bd85049f5320e75ef647258ab66 |
| `opentsense/thermal/network.py` | 0650b501a7835318798ae2d1a752754086525db5702ace301a21c6db8842d5e2 |
| `opentsense/thermal/electrothermal.py` | f695410e31fa2961f5a6cac872bf71afb3b23103c5787c4afc173af17fe21144 |
| `opentsense/thermal/runaway.py` | fc939f7328172ee07b202d68d67f4f5e7482feee2a0f3e99b3f39934f3e49759 |
| `opentsense/power/maps.py` | 07125132c48c2ef9928aed091ee230f0883c34d4b785618756ad82b77e5d2e4b |
| `opentsense/power/leaklib.py` | 8736b6aa9b5fd295a2537832b0654f3003ba3e7ceed239c00ef95b69a006bd4b |
| `opentsense/stack/model.py` | 99d9afbe84ccdea8d0375c593914341535d5907a4f5503327856797932f5a572 |
| `configs/stacks/g92b_asap7.yaml` | e79bfdba3f5b8bc7ba3f5551580dd39fde47f6376ca5e959b52b6967b28ae922 |
| `../../_build/asap7/asap7-ibex/inst_loc.csv` | f341eff24cfb8af866b158723d48bafc08fc58cc1babb706a9a528588dced29b |
| `gates/g92e/runs/main/asap7_lvt/power/k0_25.txt` | fc20c0e54f693c556da962290c88376841fc983f988ec803958208fadb45ce3c |
| `gates/g92e/runs/main/asap7_lvt/power/k0_50.txt` | 531b3889f07e1bf44665ec234426c2a4adb362c2cd2574bfc6d9769edbe36730 |
| `gates/g92e/runs/main/asap7_lvt/power/k0_75.txt` | fd7f6f2a3128a25a29252ebbe5061b746aa4ac4ef5f95e5a22608bdf3ec294ec |
| `gates/g92e/runs/main/asap7_lvt/power/k0_100.txt` | af28d3acc3d6d29154c4928e338b03c46708ba3c247e16538c17072842594235 |
| `gates/g92e/runs/main/asap7_lvt/power/k0_125.txt` | 1107e6bd66c2890aa8e987da0e8fdcd55859465640d187b05c4c2a23848e6d82 |
| `gates/g92e/runs/main/asap7_lvt/power/k2_25.txt` | d11fc9940615a69cf88682b541ece19bf9e0def110824c0bdd77992e04a92e48 |
| `gates/g92e/runs/main/asap7_lvt/power/k2_50.txt` | bd435296f1037e08a8292335c1714817b56b4820611870d1cc79df4712540047 |
| `gates/g92e/runs/main/asap7_lvt/power/k2_75.txt` | 66b005f15a50f4bd3364f03c30cee97f80f9dfe5049d749ba108d97836bb70ba |
| `gates/g92e/runs/main/asap7_lvt/power/k2_100.txt` | 1a2f6782ed2ce6724ba4bcfb183ba2716428fe726ce20680ac506edc8111f313 |
| `gates/g92e/runs/main/asap7_lvt/power/k2_125.txt` | 54fe19c4a583ed5563ff34f16a496f2541be23723b15665c8386b522d4ef5f69 |
| `gates/g92e/runs/main/asap7_lvt/power/k3_25.txt` | fa0ce1b5fc1a6cbfae48f0100ec931debace498ef6d0ec503d4e0098fc99136d |
| `gates/g92e/runs/main/asap7_lvt/power/k3_50.txt` | 2ebfb54f7450d345d16d2cdd00ec8d1f8d95877aedaa681cdc9e78ae6e287263 |
| `gates/g92e/runs/main/asap7_lvt/power/k3_75.txt` | 8067e21a7f648b04bbc85692730a6de1d560adfa10367c4360136a96046004df |
| `gates/g92e/runs/main/asap7_lvt/power/k3_100.txt` | 0c5b09ec965a357162eaaedb65c908cd0965ffaab9d80e21a66afae1749ab6eb |
| `gates/g92e/runs/main/asap7_lvt/power/k3_125.txt` | b4ab7d4c908419324a0efe2ba9d70c245e10f261e2aa583a920a19be97ceaf74 |

Amendments go below, dated, each with its reason. A valid FAIL is never re-run.

- **A1, 1 Jan 2027, before the run started.** Run with one worker instead of two:
  `python -B gates/f80/dry/periodic.py gates/f80/runs/gated/periodic.json k0,k2,k3 1`, medium, 2 GB (one worker peaked
  at 1.44 GB in `dry/settle_check.json`'s run). Reason: the two-worker launch waited 12 h in the slot queue at 3.6 GB
  without starting, and gave up. Each job is computed alone from the same inputs, so the worker count changes only the
  wall time (about 17 h); rows, bars, validity and pins are unchanged.
