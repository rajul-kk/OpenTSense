# F53 draft: dynamic supply droop on core-supply ring-oscillator sensors

Proposed 30 Nov 2026. Not run. Builds on G97 (static IR), G106 (sensors simulated as circuits).

## Question

G97 found static IR drop is small on our layouts: a worst tile squeeze of 2.55 mV (Ibex) and 5.02 mV (TPU tile), or
0.36% and 0.72% of VDD. So nominal-VDD power maps stand. G106 then put ASAP7 ring oscillators on the core supply.
- At G97's squeeze, the field model's RMSE went from 0.28 / 0.32 K (regulated supply) to 0.55 / 0.50 K.
- With the squeeze scaled to G84's power density, it went to 1.47 / 1.11 K. Still well below the average (3.21 /
  2.98 K).

G106 left out dynamic droop (`../g106/README.md`, "Not claimed"). Real chips budget for it: commonly 5-10% of VDD at
the peak (ASSUMED, an industry design range, not measured here).

- (a) Does the field model still beat the average on every chip when core-supply ring oscillators also see
  power-correlated dynamic droop at a typical budget?
- (b) How much RMSE does each droop level add over the regulated supply, and at what level does the field model stop
  beating the average?

This is a sensing question (RQ3, sensor realism). Power maps are not changed: G97 bounds the local power change from
supply drop at about 0.7%, and droop lasts nanoseconds against millisecond thermal time constants.

## Model (to fix at the dry run)

A ring oscillator counts cycles over a gate window (microseconds). What reaches the reading is the droop averaged over
that window, not its peak. Per sensor j in case n:

    squeeze_mV[n, j] = static[n, j] + A * VDD * eta[n, j] * p[n, j]

- `static`: G106's squeeze at the sensor (`../g106/run.py`, `squeeze_mV`), unchanged.
- `A`: peak droop budget as a fraction of VDD (0.7 V). Arms 0.05 and 0.10.
- `eta`: the share of the gate window spent in droop. Drawn per reading as Uniform(0, 2 * eta_bar). This is the random
  part, which the estimator cannot model away. eta_bar is fixed at the dry run from a stated first-droop shape
  (damped resonance, tens of ns) and event rate; it is an ASSUMED parameter, reported with a sensitivity row.
- `p`: local block power density over the die's maximum in that case, in [0, 1]. Droop follows current, and G97 found
  the squeeze tracks power over the map (Spearman 0.76-0.84). So the error is structured, not white.
- Sensors outside the active block get static + 0 (the dark area draws little current, as in G106).

The sensor itself is G106's ASAP7 ring (one-point trim, SS/TT/FF corner per chip), entered through
`bench.readings.read_circuit(..., squeeze_mV=...)` as G106 does. No new sensor code.

**Told noise.** G106 could not separate the squeeze itself from the larger noise the estimators were told (0.90
against 0.56 K). F53 scores each droop arm twice: once with the told noise inflated, as G106 did, and once with the
told noise fixed at the regulated profile's. The gated number uses the inflated one (an honest estimator knows its
supply is noisy); the fixed one is reported to separate the two effects.

## Dry run (before registration)

- Chips 1-5 (G106's dry chips), G84's case set rebuilt to its recorded sha256.
- Print, per arm: the droop distribution at the sensors inside the block (mean, p90, max mV), the implied temperature
  error through the ring's supply sensitivity, the told noise, and the field-model and average RMSE.
- Find by bisection the droop level at which the field model ties the average on the dry chips. That level, rounded
  up, becomes the can-fail control arm (predicted to fail). If no tested level up to 20% of VDD fails, report it: the
  ranking is then robust by construction and (b) is the claim.
- Noise floor: the regulated profile run twice with different salts on the dry chips, as G106.
- Cost: G106's run took minutes per profile; expect under 30 min for 4 arms x 2 told-noise variants x 10 chips.

## Proposed bars (set at registration by triage, under the student's delegation)

- (a) A = 0.05, inflated told noise: field model minus average, 95% group-bootstrap interval below 0, on both dies, in
  at least 8 of 10 chips (G106's bar).
- Validity: the can-fail arm fails (the field model does not beat the average on most chips), and the regulated
  profile reproduces G106's chips-21-30 numbers.
- (b) reported, not gated: RMSE per arm and both told-noise variants, per corner.

## Lints to check in full at the dry-run design

L23/A4 (one population per comparison: the same chips and cases in every arm), A31 (same aggregation as G106), L110
(eta_bar and the arms fixed before scoring), L130 (the error is power-correlated: report the per-die mean bias
separately from the RMSE), and G106's own lints.

## Not claimed

No PDN or package simulation: the droop shape, event rate and budget are assumptions, swept rather than computed. One
stack (G84 / G71), steady state, 8 sensors per die on G84's grid, no within-die mismatch or self-heating. Regulated
sensor supplies, the usual remedy, are G106's gated profile.
