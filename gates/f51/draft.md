# F51 draft: realistic moving hotspots

Proposed 27 Nov 2026. Part (a) registered 2 Dec 2026 (`registration.md`; 5 re-check rounds, dry `dry/runcheck-v9`).

## Question

G69 showed that conformal margins calibrated without the synthetic moving-hotspot family F3 fail on it (+13.8 points
over target). F3 is a stress test: its hotspots wander in ways real chips do not. F51 asks the same question with
movement that has real causes:

| Source of movement | Where it comes from |
|---|---|
| Per-core program schedules | G81c |
| Sleep and idle phases (`wfi`) | G109 idle windows |
| Gated idle blocks | F50 |
| DRAM traffic on memory-on-logic | F49 |

- (a) Do margins calibrated on some realistic movement sources hold coverage on a held-out source?
- (b) How far does realistic movement move the peak, compared with F3 (in mm, and in how much cooler the old peak site
  becomes)?

Splits are by movement source and program, never by window. A can-fail control: margins calibrated on the static
Embench windows only, which should fail if the movement is real.


## Source inventory (28 Nov 2026; read from code and READMEs, nothing scored)

| Source in the question | What exists | Stack, die | Per-window spatial movement? | Status for F51 |
|---|---|---|---|---|
| Per-core program schedules (G81c) | G81c's 13 × 13 tile testbed (G69's exploratory 62-plant chain); tiles run G81b program *power levels*, but which tiles are busy and for how long is still G44's synthetic phase structure (`g81c/README.md`, "Not tested: real schedules") | G69 plant, not G71/S2 | yes, but the movement is synthetic | **not a realistic source as built**: there is no real schedule trace |
| Sleep and idle phases | G109's `idle` program windows; G84 `make_cases` gives an asleep segment 0 W (`g84/make_cases.py`, "idle asleep") | G71 `bot`, S2 `base` | on/off only | usable; already in G109 train+cal (`idle` group) |
| Gated idle blocks (F50, F50b) | per-program mean dyn_W scaled; the spatial shape stays G109's ungated `timeline.csv` (F50b registration §3) | G71, S2 | **no** (shape fixed) | **no movement as built**: only a new map-level build would add it |
| DRAM traffic (F49) | per-window, per-bank DRAM-die maps from G81f's controller | S2 DRAM dies d0-d7 | yes | usable; F49's test split is already scored (post-hoc: nsichneu 6.34 W per die), so F51 needs fresh programs |
| (implicit) Program phases within the CPU | G84/G109: each program's 20 segments carry a 4 × 4 regional toggle share of the Ibex block | G71 `bot`, S2 `base` | yes, at 4 × 4 | usable; this is the "static Embench" control's own spread |

Consequences for the design (to settle at the dry run, before any bar):
1. A leave-one-source-out split needs one common stack. Only S2 carries two moving sources (CPU segment shares and
   DRAM traffic). G71 carries one, plus the G84 TPU workloads.
2. Two of the four named sources give no realistic movement as built (G81c schedules, F50 gating). Dropping them,
   or building real per-core schedules, changes the scope. That is the student's question; it blocks registration, not the
   dry run.
3. First measure part (b), on train/cal power maps only: peak displacement (mm) and old-peak cooling per source,
   against F3 and against the Embench segments' own window-to-window spread (same aggregation). F46 found
   Embench-calibrated margins cover 0.993 / 1.000 on unseen programs. If realistic movement is no larger than that
   spread, the static-only control cannot fail, and (a) is INCONCLUSIVE by construction; then (b) is the registrable
   claim.
4. Group unit: with source as the group there are at most 3 calibration groups, and DWR at alpha 0.10 needs about 9
   for a finite quantile. Program-within-source is the likely unit, and the held-out source becomes a shift test.
5. State whether the estimator is frozen (G110's) or refit on the calibration sources. F46's frozen `ridge_map` missed
   every concentrated-hotspot case, so a frozen estimator tests the estimator, not margin transfer.
6. The held-out test is built fresh (never-scored programs, reproduction proof, pinned hashes), as in F46.

## Part (b) dry design (29 Nov 2026; written before any number is computed)

Design checks: one population per contrast (train+cal cases only, the same die on both sides of every ratio, the
same aggregation for the source and for its reference); the Embench spread is computed with the same pairs,
quantiles and mean over programs as each source; cost measured (loading three 15-20 MB case sets; the F46 hotspot
comparator solves 160 cases on g71's operator, about G109's 64 s / 1.5 GB build); no operating point is chosen here
and nothing is scored; moving hotspots are defined by what the generator does.

**Data.** G109 `g71.npz` and `s2.npz`, F49 `s2_real.npz`, train and cal rows only: test rows are dropped at load and
the script asserts that no case with split `test` reaches a statistic. The stored `T` (K above ambient) is used, so
"old-peak cooling" is a temperature quantity. Comparator with a known failure: F46's `hotspot_powers` (the G69 F3
analogue on g71) run with a fresh seed (5101, not F46's 4603) into `gates/f51/dry/`; F46's scored
`g71_hotspot.npz` is not read. G69's own F3 is on a different plant (G44, transient) and is not rebuilt here
(G81c: 34 min, two failed dry attempts); if it is needed later it is compared in die fractions.

**Statistic (order-free).** Cases are steady states with no window index, so movement is measured over pairs of
cases, both orders. For a die d and an ordered pair (i, j), with a_i the hottest cell of T_i on d:
- displacement = |a_i - a_j| in mm (cell pitch x index distance);
- spatial cooling = max T_j - T_j[a_i] (how far below the new peak the old peak site sits; 0 if the peak stays);
- raw drop = T_i[a_i] - T_j[a_i] (includes level changes; idle on/off cools with zero displacement);
- die hop = the stack-wide hottest die differs between i and j (counted, not mixed into displacement).
Aggregation as protocol section 4: median and 90th percentile over the pairs that start in program p, then the mean
over programs.

**Pair classes (sources) per die.**

| Class | Pairs | Dies |
|---|---|---|
| Embench within-program (the static control's own spread) | same program, different segment | g71 `bot`; S2 `base` |
| Program switch (a schedule that changes programs) | different non-idle programs | same |
| Idle on/off | idle with a non-idle program | same |
| DRAM traffic, real (F49) | same program, different segment | S2 d0-d7 (and `base`) |
| DRAM, seeded (G109; same-die reference for the DRAM row) | same program, different segment | S2 d0-d7 |
| F46 hotspot comparator (known failure) | same zone and different zones | g71 `bot` |

**Resolution, printed beside every result.** Smallest detectable shift = one cell: g71 50 µm, S2 500 µm. The CPU
toggle shares are 4 x 4 regions: 250 µm on g71's 1 mm block, 2.75 mm on S2's 11 mm base die. A null on S2 `base`
below 2.75 mm is quantisation of the share grid, not evidence of no movement.

**Reading rule (fixed now).** For each realistic class, ratio = its 90th-percentile displacement (and, separately,
spatial cooling) over the Embench within-program value on the same die and aggregation.
- Every realistic class at ratio <= 1.5 on both: the static-only control cannot fail; (a) is INCONCLUSIVE by
  construction and only (b) is registrable.
- Any class at ratio >= 3 on either (the noise-floor convention): (a) is viable on that class.
- Between: reported; the bar is set at registration.
Where the same-die reference is zero (seeded DRAM maps keep one shape), the ratio is undefined and the absolute
values against the resolution decide.

**Predictions.** g71 `bot`: within-program 90th percentile displacement <= 0.25 mm (one region), program switch
<= 0.5 mm, ratio < 3. Idle: raw drop large, spatial cooling near the program-switch value. S2 `base`: 0 or one
region pitch (quantised). F49 DRAM dies: displacement of several mm (bank to bank) against 0 for the seeded maps, so
(a) is viable on S2's DRAM dies only. F46 hotspot comparator: different-zone displacement 0.25-0.9 mm and spatial
cooling well above the Embench value.

## Part (b) dry result (29 Nov 2026; train+cal only, nothing scored)

**Runs.** v1: `movement.py` as designed -> `dry/movement.json` (rc=0, 56.6 s, 1.37 GB), then post-hoc
`dry/checks.py` -> `dry/checks.json`. A check found two flaws in v1's pair classes: idle on/off mixed both
directions and weighted them 15:1 (aggregation by the starting program puts all idle -> program pairs in one
group), and `within` included idle's asleep segments. v2 (same day) keeps idle out of `within` and
`switch`, splits `to_idle` / `from_idle` (each aggregated per active program), and measures every class on S2's
DRAM dies too -> `dry/movement_v2.json` (rc=0, 54.6 s, 1.37 GB) and `dry/checks_v2.json`. v1 files are kept as run.
All numbers below are v2: mean over the 15 non-idle programs of each program's 90th percentile (`p90`). Kept
programs equal each build's train+cal `programs_by_split` (`split_check`, all true).

| Die (set) | Class | Peak displacement p90 (mm) | Spatial cooling p90 (K) | Raw drop p90 (K) |
|---|---|---:|---:|---:|
| g71 `bot` | within / switch | 0.010 / 0.091 | 0.006 / 0.342 | 10.2 / 10.4 |
| g71 `bot` | to idle / from idle | 0.111 / 0.111 | 0.195 / 0.561 | 20.6 / 12.5 |
| g71 `bot`, F46 hotspot generator (seed 5101) | same zone / different zone | 0.351 / 0.638 | 7.188 / 22.334 | 15.0 / 25.2 |
| S2 `base` (G109, seeded DRAM) | within / switch | 0.493 / 5.912 | 0.120 / 3.836 | 1.2 / 3.9 |
| S2 `base` (G109) | to idle / from idle | 4.334 / 4.334 | 1.336 / 3.141 | 20.9 / 7.7 |
| S2 `base` (F49, real DRAM) | within / switch | 0.108 / 7.345 | 0.008 / 3.007 | 1.1 / 5.8 |
| S2 `base` (F49) | to idle / from idle | 3.271 / 3.271 | 1.350 / 6.148 | 24.0 / 4.4 |
| S2 d0-d7, seeded (G109) | within | 0.067-1.386 | 0.002-0.138 | 0.5-1.2 |
| S2 d0-d7, real (F49) | within | 0.276-1.195 | 0.013-0.127 | 0.5-1.0 |
| S2 d0-d7, seeded | switch / from idle | 0.50-3.90 / 0.10-6.99 | 0.045-2.828 / 0.005-5.753 | |
| S2 d0-d7, real | switch / from idle | 4.98-7.34 / 3.09-3.38 | 1.023-2.728 / 0.537-4.900 | |

Resolution: g71 cell 50 µm, CPU share region 250 µm; S2 cell 500 µm, CPU share region 2.75 mm on the 11 mm die
(`region_um`, CPU dies only). As a share of the die side, the largest p90 displacement is 0.037 on g71 and 0.668 on
S2 (`checks_v2.json`, `disp_p90_over_side`).

Stack-wide hottest die (`checks_v2.json` `hops`): always `top` on g71 (no hops). On S2 the hottest die is `base` in
every non-idle case; in idle cases it is `d7` in 6 of 20 (G109) and 5 of 20 (F49), hence 25-30% hops on idle pairs
and none on `within` or `switch`.

**The reading rule's literal outcome (v1, as written before the run).** Program switch and idle on/off on the CPU
dies: ratios >= 3 (g71 5.7-21.8, S2 3.6-27). Real/seeded DRAM within-program: >= 3 on d0-d2 (cooling 5.3-41.6),
in the between band (1.5-3) on d1 displacement (2.79) and d3, d5, d6, d7 cooling (1.78-2.46), <= 1.5 on d4 (0.36,
1.45). By the rule, (a) is "viable" on those classes. In v2 the within-program DRAM cooling ratios are 27.3 / 34.6 /
4.0 (d0-d2), 1.56 (d3), 0.19-1.05 (d4-d7), on denominators of 0.002-0.138 K.

**Predictions that missed.**
- "g71 ratio < 3": wrong (v1 displacement 5.7 and 6.9, cooling 21.8 and 14.0).
- "S2 `base`: 0 or one region pitch": wrong for switch (5.9 / 7.3 mm) and idle (3.3-4.3 mm), more than one 2.75 mm
  pitch; right within programs (0.1-0.5 mm).
- "Idle: spatial cooling near the program-switch value": wrong in shape; it depends on direction (S2 `base`: to idle
  1.3 K, from idle 3.1 / 6.1 K, switch 3.8 / 3.0 K; g71: 0.20 / 0.56 against 0.34 K).
- "DRAM several mm against 0 for the seeded maps": wrong; the seeded maps' peaks also move, and real traffic moves
  d2-d7 no more than the seeded maps do within programs.
- Right: g71 sizes (<= 0.25 / 0.5 mm) and the hotspot comparator's range.

**Why the rule does not answer (a) (post hoc, 29 Nov).**
1. The denominators sit at or below resolution: g71 within 0.010 mm against a 50 µm cell; S2 `base` within 0.1-0.5
   mm against the 2.75 mm share region; seeded DRAM within-program cooling 0.002-0.138 K, about the 0.1 K sensor
   noise. The design only handled a reference of exactly zero.
2. Program switch and idle are not held-out sources: the static control calibrates across programs, and idle is in
   G109's train. F46 already measured unseen programs (coverage 0.993 / 1.000). Only real against seeded DRAM is a
   held-out contrast here.
3. Much of the within-program displacement is the argmax flipping between near-tied cells: of the within-program
   pairs that move, 52-100% cool the old site by less than 0.1 K (g71 96%, S2 `base` 75-80%, DRAM dies 52-100%);
   for switch and idle pairs 2-100% (seeded d0 100%; `moved_below_noise_share_of_moved`). Cooling is the quantity to lead with.

**What this run supports (descriptive only).**
- On g71's buried die, realistic sources cool the old peak site by at most 0.56 K at the 90th percentile (waking
  from idle), against 7.2-22.3 K for F46's hotspot generator on the same die. That generator puts 75% of the bottom
  die's active-block power (1.07 W x U(0.9, 1.1); the 0.4 W dark power stays spread) on a 0.2-0.4 mm rectangle per
  zone, and 75% of the top die's block power (4.55-6.94 W by TPU workload, x U(0.9, 1.1)) on a 0.3-0.6 mm rectangle
  at a random cell in every case (`build_cases.py` `BOT_SIDE`, `TOP_SIDE`), so its numbers are concentration plus movement, not
  movement alone. g71 `bot` sits under that top die, so its numbers are the die's peak, not CPU movement alone.
- On S2, the largest realistic cooling is waking from idle (base 3.1 K seeded, 6.1 K real; DRAM dies up to 5.8 K
  seeded, 4.9 K real), then program switches (up to 3.8 K). Within a program it stays at or below 0.14 K on every
  S2 die. There is no hotspot comparator on S2, so S2 numbers are not compared with 22 K.
- Real against seeded DRAM traffic (the only held-out contrast): within programs both stay at or below 0.14 K
  cooling; across switches real traffic gives 1.0-2.1 K against 0.05-0.21 K on d0-d2, and 2.3-2.7 K against
  0.8-2.8 K on d3-d7 (1.0-3.0 times seeded).
  Why the seeded maps' peaks move is unverified: the base die below changes with the program, and each seeded die
  also has its own +-15% factor per case (`make_cases.py`, `P_nom * rng.uniform(0.85, 1.15)`).
- Not contradicting F49: F49's failure came from one test program's power level (6.34 W per die), which train+cal
  cannot show.

**Open for (a).** Decide it with the held-out source (real DRAM) against the pooled calibration spread (within +
switch + idle, both directions) on the same die, as a new exploratory output (v1 and v2 stay as run). On g71, with
realistic cooling at most 0.56 K against 22 K for concentrated hotspots, and F46's margins already covering unseen
programs, (a) is unlikely to be able to fail there; on S2 the idle-wake direction (up to 6.1 K) is the case to check
first.

## Part (a) exploratory proxy design (29 Nov 2026; written before any number is computed)

Not part (a) itself: no estimator is fitted or scored, so no margin is tested. It asks whether movement alone could
make (a) fail on S2, using the movement statistic as a stand-in for the estimator's error. Design checks: one
die per comparison (calibration and held-out pairs use the same statistic and aggregation); same pairs and mean over
programs as part (b); spatial cooling is per direction (both idle directions enter the pool as separate pairs); cost:
the part (b) loads, about 1 min, 1.4 GB; the threshold quantile 0.90 is fixed here, not chosen after looking.

**Data.** S2 only (G71 carries one moving source, so it has nothing to hold out). Train+cal rows of G109 `s2.npz`
(calibration source: seeded DRAM plus CPU segment shares) and F49 `s2_real.npz` (held-out source: real DRAM traffic),
dies `base` and d0-d7. F49's test rows stay unread.

**Statistic.** Spatial cooling per ordered pair (part (b)), pooled over the four classes (within, switch, to_idle,
from_idle), each pair labelled by its active program. Threshold q = the 0.90 quantile of the calibration pairs,
each program weighted equally. Exceedance = share of a program's pairs above q, then the mean over programs.
- Held-out exceedance: q from all 16 calibration programs, applied to `s2_real`'s pairs.
- Unseen-program reference (noise floor): leave one calibration program out, q from the other 15, exceedance on
  the left-out program, mean over programs (the analogue of F46's unseen-program coverage).
- Static-only control: the same two numbers with q from the `within` class only.

**Reading rule (fixed now).** Per die, excess = held-out exceedance minus the unseen-program reference.
- excess >= 0.10: movement alone can push the held-out source outside the calibration spread; (a) can fail on
  this die, and it is the die to register first.
- excess <= 0.03: movement gives no reason for (a) to fail there.
- between: reported, unclear.
The static-only control should show a larger excess than the pooled one if the idle and switch movement is real.

**Predictions.** d0-d2 (real switch cooling 1.0-2.1 K against 0.05-0.21 K seeded): excess >= 0.10 with the pooled
threshold. `base`: excess <= 0.03 (the CPU shares are the same in both builds; only DRAM heat differs). d4-d7:
<= 0.03. Static-only control: larger excess on every die.

## Part (a) exploratory proxy result (29 Nov 2026; train+cal only, no estimator)

Run: `held_out_a.py` into `dry/held_out_a.json` (rc 0, 6.7 s). A post-hoc noise floor was added afterwards: the
d0-d2 pooled thresholds (0.04-0.16 K) sit at the 0.1 K sensor noise. That rerun went into `held_out_a_v2.json`
(7.9 s; every v1 field identical). Exceedance means the share of pairs above the calibration's 0.90 threshold, mean
over programs. "Above noise" uses max(threshold, 0.1 K).

| Die | Pooled threshold (K) | Held-out exceedance | Unseen-program reference | Excess | Held-out above noise | Static-only excess |
|---|---|---|---|---|---|---|
| base | 3.523 | 0.152 | 0.096 | +0.057 | 0.152 | +0.290 |
| d0 | 0.037 | 0.585 | 0.098 | +0.486 | 0.480 | +0.719 |
| d1 | 0.096 | 0.527 | 0.097 | +0.430 | 0.526 | +0.679 |
| d2 | 0.163 | 0.447 | 0.097 | +0.350 | 0.447 | +0.652 |
| d3 | 0.661 | 0.304 | 0.100 | +0.204 | 0.304 | +0.409 |
| d4 | 1.160 | 0.265 | 0.098 | +0.167 | 0.265 | +0.367 |
| d5 | 1.368 | 0.259 | 0.099 | +0.159 | 0.259 | +0.314 |
| d6 | 2.025 | 0.205 | 0.103 | +0.102 | 0.205 | +0.254 |
| d7 | 2.610 | 0.175 | 0.106 | +0.069 | 0.175 | +0.265 |

**Reading rule, literal.** Excess >= 0.10 on d0-d6: movement alone can push the held-out source outside the
calibration spread there. d7 (+0.069) and base (+0.057) fall between, unclear. No die is at or below 0.03. The
static-only control has the larger excess on every die, as predicted.

**Predictions.** d0-d2 >= 0.10: held (+0.35 to +0.49). Static-only larger: held. base <= 0.03: missed (+0.057; the
CPU shares are the same in both builds, so the base die's extra exceedance comes from the DRAM heat conducted down,
a guess not checked). d4-d7 <= 0.03: missed (+0.07 to +0.17).

**Noise.** The noise floor barely moves the held-out rates (d0 0.585 to 0.480, d1 0.527 to 0.526, d2-d7 unchanged to 3 decimals for the
pooled threshold), so the excess is not argmax flips between near-tied cells.

**What it does and does not show.** It shows that real DRAM traffic moves the DRAM-die peaks outside the seeded
build's spread, most on the dies nearest the CPU (d0-d2). It does not show that margins fail: the statistic is
movement, not estimator error, and an estimator that reads the bank activity could follow the movement. So (a) is
worth registering on S2 with the DRAM dies as the place it can fail, and the dry run has to score a frozen and a
refit estimator (inventory consequence 5) before a bar is set. The registered test needs fresh programs (F49's test
split is spent).

**v3 correction (29 Nov; written before the v3 run).** A check found the v1/v2 reference
invalid, so the excess column above does not measure what the design says:
1. The leave-one-program-out reference leaked the left-out program. A switch pair (q, p) is labelled by its start
   program q, so it stayed in the threshold even though its cooling is measured on p's field.
2. The static-only column scored the held-out build on all four pair classes but the reference on `within` only,
   so it would show an excess even with no shift.
3. Both builds hold the same 15 active programs (not 16: `idle` is never an active program), so an unseen-program
   rate is the wrong baseline for a same-program source shift.
v3 instead scores both builds on the same pooled pairs under the same threshold. Excess = held-out exceedance minus
calibration exceedance, a paired per-program difference with a 95% program-bootstrap interval
(`metrics.bootstrap_diff`, one value per program; the threshold is fixed, not re-estimated per resample). Per-class
rates are reported because the pool is 82.6% switch pairs (per program: 380 within, 5,600 switch, 400 to_idle and 400
from_idle). The reading rule keeps its cut-offs, plus an interval condition: excess >= 0.10 with the interval's
lower end above 0 means it can fail; excess <= 0.03 means no reason to fail; anything else is unclear. Output:
`held_out_a_v3.json`. v1 and v2 stay as run.

**v3 result** (`held_out_a_v3.json`, rc 0, 8.9 s). Excess = held-out minus calibration exceedance on the same pairs,
with a 95% program-bootstrap interval (15 programs).

| Die | Threshold (K) | Held-out | Calibration | Excess [95%] | Above-noise excess | from_idle held / cal | switch held / cal |
|---|---|---|---|---|---|---|---|
| base | 3.523 | 0.152 | 0.100 | +0.052 [+0.040, +0.068] | +0.052 | 0.29 / 0.16 | 0.16 / 0.11 |
| d0 | 0.037 | 0.585 | 0.098 | +0.487 [+0.344, +0.626] | +0.464 | 0.65 / 0.04 | 0.60 / 0.11 |
| d1 | 0.096 | 0.527 | 0.100 | +0.427 [+0.315, +0.554] | +0.444 | 0.65 / 0.19 | 0.54 / 0.10 |
| d2 | 0.163 | 0.447 | 0.100 | +0.347 [+0.214, +0.498] | +0.347 | 0.63 / 0.13 | 0.45 / 0.11 |
| d3 | 0.661 | 0.304 | 0.099 | +0.205 [+0.061, +0.372] | +0.205 | 0.48 / 0.24 | 0.31 / 0.09 |
| d4 | 1.160 | 0.265 | 0.100 | +0.165 [+0.030, +0.324] | +0.165 | 0.47 / 0.36 | 0.27 / 0.10 |
| d5 | 1.368 | 0.259 | 0.100 | +0.159 [+0.023, +0.320] | +0.159 | 0.43 / 0.25 | 0.27 / 0.10 |
| d6 | 2.025 | 0.205 | 0.100 | +0.105 [+0.001, +0.234] | +0.105 | 0.37 / 0.15 | 0.22 / 0.11 |
| d7 | 2.610 | 0.175 | 0.100 | +0.076 [+0.009, +0.179] | +0.076 | 0.33 / 0.17 | 0.18 / 0.11 |

Reading rule (v3): d0-d6 can fail (excess >= 0.10, interval above 0). d6 is borderline, with a lower end of +0.001.
base is unclear: its interval [+0.040, +0.068] sits inside (0.03, 0.10). d7 is unclear: its point estimate +0.076 is
below 0.10, and its interval [+0.009, +0.179] spans both cut-offs.

The interval is anti-conservative. Switch pairs are scored on the destination program's field, so the 15
per-program differences share destination programs and are not independent; the threshold is also held fixed. Read
"interval above 0" as indicative only, and do not lean on d6.

The noise floor changes the pooled excess only on d0 and d1, by at most 0.023. On d0, held-out drops 0.585 to 0.480
and calibration 0.098 to 0.016, so the two drops partly cancel. Above noise, the d0-d2 excess is still +0.35 to +0.46:
it is not argmax flips between near-tied cells.

The within-program class barely moves (held-out 0.00-0.12, at the raw threshold). Switch pairs supply 81-89% of the
pooled excess on every die, because they are 82.6% of the pairs. Idle wake (from_idle) has the largest per-class gap
on base (0.29 against 0.16) but supplies about 14% of base's excess.

**Static-only control (v3).** The `within` thresholds are at or below the sensor noise (0.000-0.087 K), so they are
read above the 0.1 K floor. Above noise, the held-out build exceeds them on 0.29-0.53 of its pooled pairs on every
die, against the nominal 0.10. The calibration build exceeds them on 0.42-0.61 on d3-d7 and base, but on only
0.02-0.16 on d0-d2. So a static-only calibration fails on the held-out build on every die, and on the calibration
build itself away from the CPU. The held-out minus calibration column under this threshold compares the builds, not
whether the control fails: above noise it is +0.31 to +0.46 on d0-d2, +0.016 on d3, and negative on d4-d7 and base.
On those dies the seeded build exceeds the sub-noise within threshold more often; at the pooled thresholds the
held-out build exceeds more on every die. `per_class` rates are at the raw threshold. The v1/v2 sentence "the
static-only control has the larger excess on every die" was an artefact of finding 2 and is withdrawn.

**What it does and does not show (replaces the v1/v2 paragraph).** Real DRAM traffic makes the old peak site cool by
more than the seeded build's 0.90 threshold far more often on d0-d6, mainly through program switches (81-89% of the excess).
Spatial cooling mixes peak displacement with the field's contrast, so this is "movement-weighted cooling", not
displacement alone. It does not show that margins fail: there is no estimator, and one that reads bank activity
could follow the movement. (a) is worth registering on S2 with the DRAM dies d0-d2 as the first place it can fail. Its
dry run must score a frozen and a refit estimator (inventory consequence 5) before a bar is set, on fresh programs
(F49's test split is spent).

## Scope (student, 30 Nov-1 Dec 2026)

The student took the defaults (30 Nov):
- stack S2; real DRAM traffic is the held-out source; dies d0-d2 are gated, d3-d7 and `base` reported;
- G81c's schedules and F50's gating are dropped as sources (neither moves anything as built; inventory above);
- the refit estimator is gated, the frozen one reported.

## Part (a) dry design (1 Dec 2026; written before any number is computed)

Design checks: each coverage is on one die, with calibration and test from the same build recipe; cost below; alpha
0.10, folds and seeds are F46's, not chosen here; movement is what the DRAM controller does with the program's own
requests; the dry readers assert that no `test` row is read; coverage is per program group, then the equal-weight
mean; the dry and the gate use the same statistic.

**Estimator and margin: F46's procedure, unchanged.** `ridge_map` is fitted on the train+cal split. The conformity
score is the max-over-map error on the die. Out-of-fold scores come from 4 grouped folds x seeds 0-2, and the
half-width is `dwr_pool` at alpha 0.10 (`f46/run.py` `calibrate`, `probe._fit_arms`). Coverage is each test
program's covered fraction, then the equal-weight mean over programs and seeds. `ctrl_median` (alpha 0.50) is the
negative control, as in F46.

**Arms.**

| Arm | Fit and calibration | Test cases | Role |
|---|---|---|---|
| refit | `s2_real` (F49's real DRAM maps) train+cal | fresh programs, real DRAM | gated: margins from realistic movement, on held-out programs |
| frozen | G109 `s2` (seeded DRAM) train+cal = G110/F46's fit | fresh programs, real DRAM | reported: source shift (seeded -> real) |
| seeded | G109 `s2` train+cal | fresh programs, seeded DRAM | reported; the base-die rebuild must equal F46's `s2_workload` (validity) |

**Fresh programs for the gate.** Every captured Embench program is used: G109's 20 (F49 spent its 4 test ones on
these dies) and F46's 5. F46's `cubic`, `minver`, `nbody`, `primecount`, `st` are the only programs whose DRAM dies
were never scored. F46 scored them on S2's `base` die only, with seeded DRAM, and their DRAM traffic was never
computed. Disclosed; whether this makes them spent is decided with the bars. If either check says yes, the fallback is a new capture of non-Embench programs (about 1.6 h, plus the DRAM chain).
Their request traces (G81e's step-1 simulator on F46's scaled hex) and DRAM energies (`f49/dry/banks.py`'s chain,
with F46's timelines and cycle counts) are computed **inside the gated run**, after registration, as in F49.

**Level against movement (fixed now, before any fresh energy exists).** F49 failed on one program's power level
(nsichneu 6.34 W per die), not on movement. Each fresh program's mean DRAM-die power is compared with the train+cal
range of program means in `s2_real`. The gated coverage uses all 5 programs. If it fails, the record gives coverage
without the out-of-range programs. A failure carried only by out-of-range programs is reported as "level", and
otherwise as "movement". This label is reported and does not change the verdict.

**Dry run (train+cal of `s2_real` and `s2` only; nothing fresh is touched).** Leave one program out over the 15
active train+cal programs (`idle` stays in the fit). For each left-out program p, both arms refit on the other
groups by F46's procedure and score p's real-DRAM cases on d0-d7 and `base`:
1. the coverage per die and arm, and the seed SD of the group-mean coverage (the bar's noise term, F46's form);
2. the can-fail check: the frozen-like arm (fitted on seeded, tested on real) should fall below the refit arm on
   d0-d2 if the v3 movement proxy is right; if both cover about 1.0, (a) cannot fail and the bars must say so;
3. `ctrl_median` below 0.75 on every die (the control can fail);
4. cost: wall time and peak RAM.

**Predictions.** Refit on d0-d2: coverage 0.85-1.0 (realistic traffic is in its calibration). Frozen-like on d0-d2:
below the refit arm by at least 0.10 (the proxy's excess was +0.35 to +0.49). `ctrl_median` 0.2-0.4.

## Part (a) dry result (1 Dec 2026; train+cal only, nothing fresh touched)

Run: `dry/lopo_a.py` -> `dry/lopo_a.json` (rc 0, 1784 s, 0.17 GB). Leave-one-program-out over the 15
active train+cal programs; coverage = mean over left-out programs, then over seeds 0-2 (`group_mean`), with the seed
SD and the worst program (`group_min`).

| Die | refit `dwr_pool` (SD, worst) | refit `ctrl_median` | frozen `dwr_pool` | frozen `ctrl_median` |
|---|---|---|---|---|
| d0 | 0.981 (0.015, 0.78) | 0.558 | 0.000 | 0.000 |
| d1 | 0.964 (0.033, 0.63) | 0.568 | 0.000 | 0.000 |
| d2 | 0.982 (0.022, 0.78) | 0.549 | 0.000 | 0.000 |
| d3-d7 | 0.972-0.991 (0.010-0.025, 0.63-0.90) | 0.528-0.550 | 0.000 | 0.000 |
| base | 0.984 (0.005, 0.85) | 0.527 | 0.000 | 0.000 |

**The frozen arm's 0.000 is real, not a bug** (`dry/debug_frozen.py`, one left-out program, crc32). The seeded fit
predicts the real cases' peaks well (median true / predicted 14.75 / 14.92 K on d0, 35.59 / 35.61 K on `base`), but
its max-over-map error on them is 0.58-2.95 K, against 0.06-0.33 K on the seeded cases its margins come from. Real
DRAM traffic changes the maps' shape (bank structure) where the seeded maps are smooth, so margins set on seeded
errors are about ten times too narrow. In margin terms, the source shift is total and the peak survives.

**Against the predictions.** Refit 0.85-1.0 on d0-d2: held (0.964-0.982). Frozen below refit by at least 0.10:
held, far beyond (0.000). `ctrl_median` 0.2-0.4: missed (0.53-0.57). It still lands below 0.75 on every die, so the
control can fail.

**What this means for the bars (proposal).**
- The frozen arm cannot pass, so reporting it adds nothing new at the gate. Keep it reported only (student's default).
- The refit arm is the real test. F46's form gives max(0.75, 0.90 - sqrt(0.09 / 5) - 3 x SD): 0.75 on d0-d2 (SD
  0.015-0.033). The dry's worst single program is 0.63-0.78, so one fresh program out of five can fail and still
  pass the bar, as in F46.
- The dry did not compute DRAM power ranges per fold, so it says nothing about level. (A sentence here claiming the
  left-out programs stay in range was unverified and is withdrawn; in leave-one-out, the uniquely
  highest and lowest programs are out of range by construction.)

## Bars (1 Dec 2026; two independent checks; the stricter answer is taken per part)

| Part | Check 1 | Check 2 | Taken |
|---|---|---|---|
| refit `dwr_pool` on d0, d1, d2 | >= 0.75 each (F46's form floors at 0.75; all 3,003 five-program subsets of the dry clear it, worst 0.893) | >= 0.75 each | **>= 0.75 on each of d0, d1, d2 (conjunction)** |
| `ctrl_median` control | < 0.75 on each of d0-d2, else INCONCLUSIVE | the same | **the same** |
| frozen arm | reported only | reported only | **reported only** |
| F46's 5 programs as the sealed set | valid, with disclosure | **spent**: F46 scored max-over-map coverage on them in the same stack; use newly captured programs fixed before any trace | **spent: new programs** |

**Corrections to the design above (amendments, not silent rewrites).**
1. *Claim (both checks, blocker).* Real DRAM is not held out in the gated arm; only programs are. The gated claim
   is **unseen-program coverage under real DRAM traffic on d0-d2**. The seeded -> real transfer is the frozen arm,
   reported only. "Real DRAM traffic is the held-out source" in the scope list means the source F51 adds, not the
   gated split.
2. *Frozen arm's 0.000 (check 1).* It is not evidence for the movement proxy. The seeded maps (`make_cases.py`
   seeded DRAM) and F49's real maps use different bank layouts (16 seeded banks against 8 banks plus an IO strip),
   so a seeded fit meets an unseen static shape, even with no movement: it is 0.000 on `base` and d7 too. The
   gated can-fail control is `ctrl_median`.
3. *Level label (both, blocker/should).* "Level" against "movement" is not identifiable: an out-of-range program
   also changes shape, and an in-range one can still burst. Replaced by a descriptive, reported-only tag per fresh
   program: `dram_power_range` = `below` / `within` / `above` the range of the 15 active train+cal programs' mean
   power over d0-d7 (two-sided; `idle` excluded); plus each program's per-segment maximum DRAM-die power and `base`
   power. If the refit bar fails, the record gives coverage per program and the coverage over the `within`
   programs (or "unavailable" if none). The verdict stays on all programs.
4. *Gated build (check 1, blocker).* The fresh programs are scaled with the pinned train-only constants (CPU
   `med` and DRAM `k`, from G84's 12 train programs), never recomputed from test programs. `banks.py`'s G109 paths
   and its G81f reference check do not exist for new programs; the gated builder runs the reproduction controls on
   train+cal before the seal (banks-v3 bit for bit, `s2_real` train+cal rebuild bit for bit under the same thread
   settings as F49), and on the fresh programs checks `dramctl.check` (no timing violations), window alignment and
   controller backlog.
5. *Dry script (both, should/nit).* `lopo_a.py` now indexes explicit train/cal rows, asserts both builds share dies,
   sensors, R and map shape, and refuses non-finite scores or half-widths; the rerun adds half-widths and per-seed
   coverage. The dry's seed SD averages 15 different calibrations per seed, so it understates the gated run's seed
   jitter; this does not move the bar (the 0.75 floor holds for any SD >= 0.0053). The dry has K = 15 calibration
   groups, the gate 16; the dry's frozen arm is refit per fold, the gate's uses all 16.
6. *Validity checks* the gated run carries: both checks' lists, merged into the registration.

**Open for the student: the new programs.** Every Embench program is used. New programs mean a new capture (G81b
simulation, G81e request traces, F49's DRAM chain; about 1.6 h for 5, plus the build) from another benchmark suite,
for example BEEBS (GPL-3.0), MiBench (mixed licences) or CoreMark (its own licence). The source files would sit in
the repo as F46's do. A different suite also adds a suite shift on top of the program shift (check 1), disclosed.

## Fresh programs (BEEBS; student 1 Dec: "BEEBS"; rule fixed before any build or run)

- **Source:** BEEBS (github mageec/beebs) at commit `049ded9f3aeb5591f553879d3a0376b8614e9422` (2019-04-24),
  GPL-3.0-or-later. The program sources used are copied with BEEBS's licence into `gates/f51/capture/beebs/`.
- **Candidates:** every BEEBS `src/` program except `template`, the 25 Embench programs already used, and the same
  algorithm under another name (`crc`, `matmult`, `matmult-float`, `nettle-md5`, `prime`, every `sglib-*`).
- **Draw:** `capture/select.py`: sorted candidates permuted with numpy rng 5151. Programs are taken in that order,
  skipping any that fails eligibility, until 5 are eligible. No score, trace, energy or power is looked at to choose.
- **Eligible:** (1) it builds with G81b's compiler line and board support, with BEEBS's benchmark source unchanged
  and BEEBS's `main.c` harness; (2) `verify_benchmark` reports correct in the gate-level Ibex dry simulation;
  (3) after G81b's scaling rule (repeat count in place of Embench's LOCAL_SCALE_FACTOR) it finishes under the
  20,000,000-cycle cap. A failure is recorded with its reason and the next program in the order is taken.
- **Disclosed:** a suite shift (BEEBS, not Embench) on top of the program shift; BEEBS is Embench's parent suite,
  with the same harness style.

**Eligibility pass (1 Dec; `capture/elig.sh` -> `capture/elig/`, log `capture/elig.log`; build and repeat-1 dry
simulation only).** miniz: fails rule 1 (its `assert` needs `stderr` and `_exit`, which G81b's board does not
provide). qsort, bs, cover, newlib-log, qurt, bubblesort: verify, done=1; loop lengths at repeat 1 are 5398, 89, 964,
55, 22527 and 76702 cycles, so every scaled run is about 1e6 cycles, under the cap. **The gated programs are the
first five eligible in draw order: qsort, bs, cover, newlib-log, qurt.** bs and newlib-log have very short loops
(89 and 55 cycles), so their scaled runs mostly repeat `initialise_benchmark` plus a short kernel; admitted by the
rule as fixed, and disclosed.

## Registration re-checks (1-2 Dec 2026)

Five rounds of checks on `registration.md`, `run.py` and `dry/make_pins.py`. Each round's fixes needed a fresh dry (runcheck-v6 to v9, arms identical throughout):

| Round | Blockers found | Fixed by |
|---|---|---|
| 1 | unpinned pre-seal references and code modules; weak pin check; non-atomic run-once guard; missing real maps seeded silently | full pins (inputs, code, image id), start and end checks, exclusive `started` marker, `real_maps_complete` |
| 2 | any manifest naming five paths accepted; no record after an Invalid or a hashing error | registered pins digest on the command line; record always written |
| 3 | pins file hashed then re-read; S2 floorplan unpinned | one read; floorplan pinned (295 inputs) |
| 4 | a code-hashing error could leave PASS | any such error is FAIL; marker straight before the handler; 90 min budget |
| 5 | none (ready to seal) | nits: dates, runtime label, docstring disclosed |
