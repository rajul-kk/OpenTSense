# F79 draft (task a10-range-dry, a10): one runaway proof for a range of LVT ibex chips

Written 25 Dec 2026. Status: draft, dry run not started. The pass bar is the owner's; no gated run happens before it.
G95 and G103 stay as recorded (D31).

## Question

open3d-thermal's a32_range_proof B1 (PASS 25 Dec 2026, `D:/Work/projects/open3d-thermal/gates/a32_range_proof/`)
proved one leakage scale safe for every chip in a box: leakage +20%, dynamic power +10%, ambient +10 K, cooling -20%,
and each material's conductivity within +-20%. On its packages the range proof kept 1.05-1.42x of leakage headroom
where the nominal chip had 4.1-5.3x. F79 asks: **ported onto OpenTSense's network, what scale does the same proof give
for G95's ASAP7 LVT ibex at the 358.15 K hot case, and how much of that proven range rests on leakage above the
125 C (398.15 K) end of the Liberty tables?**

## The change

`gates/f79/range_proof.py` (new), the range_cert core (`gates/a31_pieces/range_cert.py` in open3d-thermal, read-only there):

| Piece | Here | From |
|---|---|---|
| Tile operator | `thermal/network.py` (F78 PASS against PACT), so each material's Laplacian is exact: every edge is one material | replaces open3d's voxel `parts` |
| Per-material parts | `net.matrix(G=g * (mat == m))` minus the sink diagonal, for silicon, tim, copper; the 1 nm sink film fixed; cooling scales `net.g_sink` | new, tested: parts sum back to `net.matrix()` |
| Cases | G95's construction (`gates/g95/sweep.py` `load`): G92e's per-instance power tables for k0-k3 | copied without PACT; checked by control C1 |
| Per-chip limit | `runaway.critical_scale` (certified both ends, L78) | replaces open3d's `limit` |
| Bound for a box | `upper` (Newton then fixed-point to a checked upper solution on a per-tile base), `leak_excess`, `remainder`, `box_holds`, `cover` | ported |

`leak_excess` needs leakage convex between the points it checks. Each instance is log-linear in T between table
points and past 125 C (the last segment extrapolated), all instances of a tile share the tile's T, so a tile's
leakage is convex on every segment, and checking the segment ends and the interval ends is enough, even though the
tables are not convex across knots (L78).

## The range (sources first)

The stack (`configs/stacks/g92b_asap7.yaml`) has three materials: silicon 130, tim 4.0, copper 400 W/mK, htc 5e4.
So 8 conductivity corners, not open3d's 16, and open3d's mold width does not apply.

| Width | open3d a32 | Published spread | Source | Reading for this stack |
|---|---|---|---|---|
| Leakage | +20% | Kit's own FF corner: margin FF/TT 0.75 on LVT, about 1.33x the TT leakage | `gates/g103/README.md` (G103 record) | The kit's global corner already exceeds +20%. Between-die spread in real processes is far larger (Borkar et al., DAC 2003, "Parameter variations and impact on circuits and microarchitecture": the often-cited 20x leakage spread; figure not checked against the full text) |
| Dynamic power | +10% | Supply setpoint range about +-10% gives P ~ V^2 about +21%; F53 used 5% and 10% droop budgets as assumed scenarios | regulator patents (setpoint range, not a tolerance); `gates/f53/registration.md` | Not sourced for this design; kept at open3d's +10% and stated as assumed |
| Ambient | +10 K | ASHRAE TC 9.9 class A1 allowable inlet 15-32 C, recommended 18-27 C | ASHRAE thermal guidelines (LBL slides, SVLG 2015) | An inlet band, not a package ambient; transferred, not sourced for this stack. Centred on G95's 358.15 K hot case, like for like with G95/G103 |
| Cooling (htc) | -20% | Published lumped 3D-stack coefficients 3.6e4-4e4 W/m2K against our 5e4 (-20% to -28%) | Zhang, Sarvey and Bakir 2014 (`../stack_params.md`) | Sourced as a lumped coefficient; -20% sits at the near end |
| Silicon k | +-20% | Bulk Si k falls with T, roughly as T^-1.3 (about 148 W/mK at 300 K, about 100 at 400 K) | Glassbrenner and Slack, Phys. Rev. 134, A1058 (1964); values to check against the paper | At the 420-430 K peaks near the limit, bulk k is about 30% below 130: outside +-20%. F79 keeps k fixed per chip (no k(T)); said in the limits |
| TIM k | +-20% | Vendors 1-10 W/mK; HotSpot default 4.0 | `../stack_params.md` (HotSpot template.config, vendor note) | Grades differ far more than +-20%; +-20% is a within-grade spread, assumed |
| Copper k | +-20% | Bulk Cu about 400 W/mK, a few % change 300-400 K | standard tables | +-20% is generous; kept for the port |

**Leakage width cancels (L201).** The leakage width multiplies every instance's table, so the proven scale at width w is
the proven scale at width 0 divided by (1 + w). The dry run proves at w = 0 and tabulates w = 0.20 (open3d) and
w = 0.33 (the kit's FF corner). These are one solve, not two.

## Above the 125 C table end

At the real leakage (s = 1) G95's LVT chip is in the tables; its peaks reach 426-430 K only near the limit (f = 0.999
in `gates/g95/runs/main/asap7_lvt/sweep_asap7_lvt.json`; 401-405 K at f = 0.5). So the part of the margin that rests
on extrapolated leakage is measured two ways:

1. The whole B1 step with the cap at 398.15 K instead of 1000 K. The corner limits then become "hottest tile stays at
   or below 398.15 K" scales, the target is 0.95 of the worst of those, and `cover` proves that every chip in the box
   stays in the tables at that target. The ratio of the two targets is the share of the proven margin that needs no
   extrapolated leakage; it is set by the corner bisections, and `cover` only proves it holds for the whole box.
2. Per proven box, the largest T0 + reach (the hottest temperature the bound uses), logged.
3. The worst corner's operating point at s = 1 (status and peak), so it is known whether the real chip itself leaves
   the tables under the range.

## Dry run plan

| Step | What | Can fail when |
|---|---|---|
| C1 | Nominal chip (k, htc at nominal), 358.15 K: Network's `critical_scale` bracket for k0-k3 overlaps G95's recorded s_lo, s_hi within 1e-3 relative | the case copy or the network drifts from G95 (blocks everything after) |
| C2 | Parts test: the three material parts plus film and sink rebuild `net.matrix()` to round-off | a material is dropped or double-counted |
| B1 dry | Per window: the 8 corners' limits at the worst settings, `cover` at 0.95 of the worst corner, 16 held-out random chips | a held-out chip's runaway scale below the target; `cover` gives up (600 boxes) |
| Can-fail | `cover` at 1.05 of the worst corner's runaway scale must come back unproven | the proof proves an unsafe scale |
| 125 C | `cover` at a 398.15 K cap on the same windows | (reported) |
| Cost | k0 first: wall time and peak RAM, then the rest | |

Runs detached under a medium slot (`with_slot.sh`), k0 measured before the rest (A10, L88).

## Bars

None set. Proposed bars for the owner are at the end, after the dry run.

## Limits

- Range widths for dynamic power, TIM and copper are assumed; ambient and htc are transferred from published bands,
  not measured for this stack.
- Conductivity is constant per chip; silicon's own fall with temperature is not modelled (above).
- Global corners only (no within-die variation), as G103.

Lints checked: A4 (the range is centred on G95's own hot case, compared with G95/G103 like for like), A10 (k0 first,
time and RAM measured), A11 (detached, slot), A15/A21 (C1 reproduces G95 through the new network before any range
number), A17 (one window per unit, rows written as they finish), A18 (the network passed F78 against PACT), A25
(every width cites a source or says assumed), L76 (the can-fail run), L78 (certified per-chip limits; convexity
argued per segment), L160 (C2 pins the material split; the stack has no regions), L169 and L207 (only certified ends
enter a ratio; undecided probes raise), L201 (leakage width cancels: one solve).

## Dry run (25 Dec 2026, done)

Records: `dry/v1/c1_1000.json` (C1), `dry/v1/b1_1000.json` (k0), `dry/v2/b1_1000.json` (k1-k3; same code as k0 plus
the `at_1` field), `dry/v1/peaks.json` (`dry/peaks.py`). Scales are multiples of the real leakage.

| Window | Nominal (C1 s_lo) | Worst corner | Proven target (0.95 x) | Boxes | 1.05 x worst | 16 held-out chips | Bounds used | Proof / window time |
|---|---|---|---|---|---|---|---|---|
| k0 | 4.503 | 1.787 | 1.698 | 131 | unproven | 1.868-2.245 | 436.5-448.7 K | 1.56 / 2.12 h |
| k1 | 4.101 | 1.568 | 1.489 | 133 | unproven | 1.643-1.994 | 440.8-453.0 K | 1.20 / 1.69 h |
| k2 | 4.192 | 1.619 | 1.538 | 133 | unproven | 1.651-2.012 | 439.6-451.5 K | 0.99 / 1.39 h |
| k3 | 4.438 | 1.770 | 1.682 | 131 | unproven | 1.856-2.212 | 436.0-448.0 K | 1.97 / 2.50 h |

- **Kept margin:** the proven target is 0.36-0.38 of the nominal limit (the range costs 2.6-2.8x), against open3d's
  3.5-4x. With the leakage width put back (it divides): +20% gives 1.24-1.42, +33% (the kit's FF corner) 1.12-1.28.
  Every window keeps a proven scale above 1 either way.
- **Worst corner:** every conductivity at 0.8 on all four windows (as expected: lower k only heats).
- **Held-out room:** the lowest held-out chip sits 7-10% above the target (k2 1.651 vs 1.538).
- **125 C:** the nominal chip at s = 1 peaks at 396.9-400.9 K (k1, k2 already above 398.15 K). The worst corner
  peaks at 417.2-422.4 K on dynamic power alone and 426.4-433.3 K at s = 1. So the whole range lies above the 125 C
  table end, and every proven scale rests on the log-linear extrapolation past it. The planned run capped at 125 C
  was dropped: at the worst corner no scale keeps the chip in the tables.
- **Cost and noise:** about 7.7 h for four windows in one medium slot; peak RAM about 0.7 GB (sampled at 2 min, end
  peak not recorded). The computation is deterministic (no replicate spread). The limits are bisected to 1e-4
  relative, and C1 matches G95 within that.

## Proposed bars (for the owner; not set)

The gated run takes fresh held-out chips (new seed, 32 per window). Everything else stays as in the dry run, with
the leakage width tabulated, not run.

| Bar | Proposed | Why | Dry margin |
|---|---|---|---|
| B1 | All four windows are proven at 0.95 of their worst corner, and no held-out chip's runaway scale is below its window's target | a32's B1, which you set for open3d | 131-133 boxes of 600; lowest held-out chip 7% above target |
| Control | The proof at 1.05 of the worst corner comes back unproven on every window | shows the proof can fail | unproven on 4 of 4 |
| Reported, no bar | The proven scale with leakage +20% and +33%; the peaks against 398.15 K | the 125 C finding is a measurement, not a pass/fail | |

B1 passes on the dry data by construction, except for the held-out chips. Its real test is new chips and the 600-box
limit; the same holds for a32. A stricter alternative is a fraction of 0.97: the dry run does not show whether that
would be proven.
