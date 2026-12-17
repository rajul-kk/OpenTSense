# F63 draft: a governor that throttles on the estimated buried-die temperature (ambition a5)

Proposed 30 Nov 2026 (owner: work on a2 and a5). Not run.

## Question

Does a throttling governor that reads the estimated buried-die peak (with a calibrated margin) recover throughput
against one that reads the nearest real sensor (with a guard band), at the same rate of limit violations?

## Why it might fail, and what is different here

Three earlier tests found no gain: G62a (estimate-driven DVFS +0.1 pp over raw sensors), G65 (the estimate removed a
5.25 K raw margin but throughput did not change) and G81c (b) (the estimate's margin sat at the 0 K grid floor; the
raw-sensor governor won 0.03 pp by violating more). All three ran with a limit the uncontrolled chip rarely reached
(oracle violation 0.47% in G81c), on synthetic or G69 plants. F63 differs in three ways, fixed before the dry run:

1. **Plant and estimator.** G71's buried CPU die under the TPU die, with G79's Kalman estimator (PASS: 29.5% lower
   buried power error than quasi-static on unseen programs) and G94-validated transients.
2. **Operating point.** The limit is set on the cal split so the oracle governor throttles a stated share of the time
   (candidate 10%), so there is throughput to recover; matched violation rates are set on cal, not tuned on test.
3. **Margins on a continuous grid** (no 0 K floor): the estimator's margin is the conformal quantile of its buried
   peak error on cal (G57, F46 machinery); the raw governor's guard band is the quantile of (buried peak - nearest
   sensor) on cal at the same level.

## Method (proposed)

1. **Closed-loop plant.** Throttling changes power, so the truth must be re-solved in the loop. 3D-ICE per decision
   is too slow (G79: 0.41 s per 0.125 ms slot). Proposal: a linear time-invariant truth identified from 3D-ICE step
   responses at G79's resolution (the stack is linear with k(T) off), validated open-loop against G79's own 3D-ICE
   truth records within a tolerance fixed at the dry run, then run in the loop. Throttle = scale the CPU die's
   dynamic power by a factor from a small set (1, 0.75, 0.5) per decision window (1 ms, G79's cadence family).
2. **Three temperature sources, one governor rule:** oracle (true buried peak), estimator (Kalman buried peak +
   margin), raw (nearest sensor + guard band); the governor throttles one step when the source exceeds the limit and
   releases with hysteresis.
3. **Workloads.** G79's per-program timelines; cal programs set the limit, margins and guard bands; test programs
   unseen (fresh noise seeds; G79's test programs were scored in G79, so the governor test needs a decision on
   reuse; see below).
4. **Measures per program:** throughput (mean throttle factor over time), violation rate (share of time the true
   buried peak exceeds the limit), both averaged over programs.

## Candidate decisions (for the bar-setters)

- (a) Equal-violation throughput: estimator throughput - raw throughput >= a margin (noise-floor rule: 3x the seed
  SD of the difference), with the estimator's violation rate not above the raw's by more than a stated amount.
- (b) Calibration holds: each governor's test violation rate within a stated amount of its cal target.
- (c) A can-fail control: the estimator governor with the margin set to 0 must violate more than target.
- Gate on G71 only, or also S2 (memory-on-logic, where F51 found real DRAM movement).

## Reuse of scored programs (to settle)

G79's test programs (matmult-int, md5sum, nsichneu, qrduino) have been scored for estimation error, not for control.
A governor test on them is a new question on the same inputs; fresh programs would be cleaner but G81b has 19, and
G84's split uses all of them. Proposal: reuse G79's split with new noise seeds and state it; the reviewers decide.

## Prediction

A small but real gain where the nearest sensor sits far from the buried hotspot (raw guard band several K against an
estimator margin under 1 K): +1 to +5 pp throughput at equal violations on G71. If the cal-matched limit leaves the
raw governor rarely throttling, the gain shrinks to G81c's size.

## Not claimed

A modelled governor (no firmware, no DVFS voltage change: a power-scaling throttle); linear truth with k(T) and
leakage off in the loop; G71 (and possibly S2) only.

## Open for the owner

- Throttle as power scaling only (recommended) vs DVFS: DVFS moved to `open3d-thermal` (`p2-dvfs`).
- Reuse G79's program split with fresh seeds (recommended) or wait for fresh workloads.
- Cost: identifying the LTI plant needs one 3D-ICE step response per power bin group (the dry run measures it; a
  heavy slot if it exceeds 2 GB).

## Amendment: kill-checks before any closed loop (2 Dec 2026; owner: "do F63"; written before any number is computed)

Orientation found: G79's truth records keep only the 16 sensor sites (`record/truth-test.json`, 172 kB per program),
not the buried map; G79's Kalman estimator returns power coefficients and its identified plant reads out sites only,
so a buried peak temperature needs a new readout; G79's traces are about 0.21 s (425 slots of 0.5 ms) against a
40 ms time constant. 3D-ICE's server mode (`3D-ICE-Server`, insert powers / simulate slot / send output) is in the
pinned G94 image, so the closed-loop truth can be 3D-ICE itself rather than an identified LTI plant: deferred until the
checks below say the gate is worth building.

1. **Static headroom (`dry/headroom.py`, G109 g71 train+cal, no test row).** One-sided 90% margin of `ridge_map`'s
   buried peak vs the hottest buried sensor's reading. Kill if headroom (raw - estimator margin) < 0.25 K (G81c's
   grid step): an estimator cannot beat a raw sensor by margin where the margins are equal.
2. **Dynamic headroom** (only if 1 passes): one open-loop 3D-ICE re-solve of G79's cal traces keeping the buried map
   per slot, the Kalman readout to a buried peak, and the same two margins over time.
3. **Server spike** (only if 2 passes): one cal program open-loop through the server, parity with the emulator's
   record, per-slot cost.
Design points for the closed loop (margins calibrated open-loop meet throttled power; whether the estimator is told
the throttle; a run-count and cost table) go in the amendment that follows 3.

Prediction for 1: headroom 1-3 K (G65 removed a 5.25 K raw margin; G71's buried sensors sit on a grid, the hotspot
between them).

### Kill-check 1 result (2 Dec 2026; `dry/headroom.py` -> `dry/out/headroom.json`; G109 g71 train+cal, 80 cal cases)

| Readout | One-sided 90% margin (K) | Per cal program (depthconv / slre / wikisort / xgboost) |
|---|---|---|
| `ridge_map` buried peak | 0.289 | 0.023 / 0.216 / 0.335 / 0.255 |
| hottest buried sensor | 0.734 | 0.200 / 0.757 / 0.683 / 0.774 |
| headroom (raw - estimator) | **0.444** | 0.18-0.52 |

True buried peak rise 38.3-56.5 K (median 48.8). **Passes** the kill threshold (>= 0.25 K) but **misses the prediction**
(1-3 K): G71's 8 buried sensors already sit within 0.2-0.8 K of the buried peak. Scale: 0.44 K is about 0.9% of the
median rise, so with power roughly proportional to rise, the estimator governor could run about 1% hotter in power
while throttled; at a 10% throttle share that is of order 0.1 pp throughput, G81c's size. Not yet known: the dynamic gap
(transients may widen the raw sensor's lag behind the buried peak), which is step 2 and needs a heavy 3D-ICE re-solve
plus a new Kalman readout. Decision for the owner before that cost.

## Amendment: a fairer kill-check 1 (2 Dec 2026; owner: "try the fairer F63"; written before any new number is computed)

Two problems with kill-check 1 as run, found while explaining it:

1. **The layout is lucky.** On G71's train+cal cases the buried peak sits at cells (27-30, 30) in every case and a
   buried sensor sits at (30, 30), 100-160 um away; the field falls only 0.35 K in the first 100 um (2.5 K at 250 um,
   9.1 K at 500 um). So kill-check 1 measured a sensor on the hotspot, the case F63's question is least about.
2. **The headroom metric counts a fixed offset as waste.** A raw governor with guard band g throttles when the true
   peak reaches limit - (g - gap); its average waste is g - mean(gap), not g. A large but steady gap costs nothing once
   calibrated. The same holds for the estimator. So the waste of each readout is **q90(gap) - mean(gap)** over cal
   cases, and headroom = raw waste - estimator waste. Kill-check 1's 0.444 K is re-reported under this metric.

Arms (same data, `ridge_map` refitted on train per arm, waste on the 80 cal cases):

| Arm | Buried sensor sites (y, x; 50 um cells) | Readings |
|---|---|---|
| `asis` | G71's 8 (1 mm grid, (50, 50) absent) | stored |
| `asis_resim` (control) | the same 8 | resimulated: T at the site + N(0, noise_K), seed 63 |
| `nocentre` | G71's 8 minus (30, 30) | stored (7 sensors) |
| `shifted` | the 1 mm grid moved half a pitch to {0, 20, 40}^2, the 8 nearest the centre ((0, 0) dropped) | resimulated as above |

`asis_resim` must reproduce `asis` within 0.1 K on both wastes, or the resimulated arms are not reported. Kill rule:
the fairer F63 goes to step 2 only if headroom >= 0.25 K (G81c's grid) in `nocentre` or `shifted`; this is a design
check, not evidence for any claim, since the layout is chosen by us to put the hotspot between sensors.

Prediction (before computing): `asis` headroom under the new metric is below 0.25 K (the raw gap is mostly a steady
~0.4 K offset). `nocentre` (nearest sensor 1 mm off) and `shifted` (about 640 um off): raw gap 10-20 K, with a spread
across programs of 1-4 K because the drop scales with buried power; `ridge_map` waste under 0.5 K; headroom 1-3 K.

### Fairer kill-check 1 result (2 Dec 2026; `dry/fair.py` -> `dry/out/fair.json`; same 80 cal cases)

Waste = q90(gap) - mean(gap), K. Resimulated-readings control holds (`asis_resim` within 0.04 K of `asis` on both).

| Arm | `ridge_map` waste | raw waste | **headroom** | raw gap mean [min, max] | per program headroom | old metric |
|---|---|---|---|---|---|---|
| `asis` | 0.235 | 0.255 | **+0.021** | 0.48 [-0.07, 0.86] | -0.06 to +0.00 | +0.444 |
| `asis_resim` | 0.212 | 0.221 | +0.009 | 0.46 [-0.14, 0.79] | -0.09 to -0.01 | +0.487 |
| `nocentre` | 0.492 | 2.772 | **+2.279** | 20.94 [17.03, 24.79] | +1.44 to +2.40 | +23.19 |
| `shifted` | 0.323 | 2.109 | **+1.786** | 15.19 [12.49, 17.98] | +0.92 to +1.88 | +17.01 |

Predictions held on all three. Read: (1) on G71's own layout the headroom is nil under the corrected metric (0.02 K),
so kill-check 1's 0.444 K was the steady offset, and the as-is F63 is killed. (2) With the hotspot between sensors
(1 mm or about 640 um off), the raw sensor's gap is large (15-21 K) and swings 4-8 K with the program, so its guard
band wastes about 2-3 K, while `ridge_map` keeps the peak within 0.3-0.5 K of waste: headroom 1.8-2.3 K, every program
positive. Scale: about 4-5% of the median rise, so of order 0.4-0.5 pp throughput at a 10% throttle share (an
estimate, not measured; G62a/G65/G81c sit at 0.0-0.1 pp). Caveats: the layout is chosen by us; static cases only; the
estimator learns a fixed-floorplan hotspot (G71's peak never moves), so its edge may shrink where the hotspot moves
(G69's lesson). Next, if the owner continues: step 2 (dynamic headroom) on the `shifted` or `nocentre` layout.

## Amendment: is the moved-layout gap predictable? (2 Dec 2026; written before computing; owner chose "run F63 step 2")

Before step 2: in `nocentre` / `shifted` the raw gap looks proportional to the peak rise (gap / rise about 0.44 / 0.32 at
the min, median and max cases), so most of the raw "waste" may be the spread of the rise, which a governor near the
limit does not see. Two comparators added to `dry/fair.py`, same arms and cases:

1. **Affine raw readout:** true peak ~ a * hottest buried sensor + b, fitted on train; waste of its cal residual.
2. **Waste at the limit:** cal cases whose true peak is in the top quarter (20 of 80, around the 10% throttle point);
   waste = q90 - mean of the gap within them, for the raw sensor and `ridge_map`.

Headroom = raw waste - `ridge_map` waste under each comparator. Kill rule (unchanged threshold): step 2 runs only if
headroom >= 0.25 K under both comparators in `nocentre` or `shifted`. Prediction: the affine comparator cuts raw waste
to under 1 K and headroom to 0.2-0.8 K; the at-limit headroom is similar.

### Predictability result (2 Dec 2026; `dry/fair.py` rerun -> `dry/out/fair.json`)

| Arm | Plain headroom | Affine raw: raw waste / **headroom** (slope a) | At the limit (20 cases): est / raw / **headroom** |
|---|---|---|---|
| `asis` | +0.021 | 0.255 / **+0.020** (0.999) | 0.234 / 0.207 / **-0.027** |
| `nocentre` | +2.279 | 0.644 / **+0.152** (1.799) | 0.457 / 0.983 / **+0.526** |
| `shifted` | +1.786 | 0.621 / **+0.298** (1.513) | 0.371 / 0.561 / **+0.190** |

**Kill rule met: neither moved layout reaches 0.25 K under both comparators** (`nocentre` fails the affine one,
`shifted` the at-limit one). Most of the 1.8-2.3 K plain headroom was the spread of the peak rise: a straight-line
correction of the hottest sensor (slope 1.5-1.8) leaves 0.6 K of raw waste against `ridge_map`'s 0.3-0.5 K. Prediction
held for the affine comparator (raw waste under 1 K, headroom 0.15-0.30 K, inside 0.2-0.8 K at one end). The at-limit
figures rest on 20 cases (noisy). Step 2 is not run. F63 ends as a dry-stage negative: on G71, even with the hotspot
placed between sensors, a calibrated nearest-sensor governor leaves at most about 0.3 K for an estimator to win back,
the size of the earlier nulls (G62a, G65, G81c).
