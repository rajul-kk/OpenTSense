# `opentsense/estimate/` code notes

Moved from the docstrings on 24 Nov 2026; the code keeps a one-line summary of each.

## `opentsense/estimate/__init__.py`

### Module

Sparse-sensor temperature-field reconstruction: a Gaussian field prior fitted to simulated fields (field_model),
sensor placement (placement), calibrated uncertainty and an out-of-distribution score (calibrate), causal per-slot
power estimation with plant identification (dynamic), and a read-only IC-ThermBench loader with a cross-package check
(icthermbench, ood_check).

## `opentsense/estimate/calibrate.py`

### Module

Calibrated uncertainty for a field estimate, and an out-of-distribution score from the sensor readings alone.

Two bands, both of the form mean +- q * std (std from the Gaussian posterior):
- marginal:     each pixel is inside with probability >= 1 - alpha; q is the conformal quantile of the pooled per-pixel
                scores |T - mean| / std over the calibration fields.
- simultaneous: the whole field is inside with probability >= 1 - alpha; q is the conformal quantile of the per-field
                score max_i |T_i - mean_i| / std_i.
Split conformal (Vovk et al. 2005; Lei et al. 2018): the guarantee needs the calibration and test fields to be
exchangeable. Across packages it is not guaranteed, which is what `ood_report` measures.
For the marginal band the pooled pixels of one field are not independent, so its guarantee is over a random pixel of a
random field, and the finite-sample correction uses the number of fields.

### `ood_report`

OOD flag from the readings' Mahalanobis distance. Threshold: the conformal (1 - alpha) quantile of the calibration
scores (so the in-distribution false-alarm rate is about alpha), and the chi-squared(m) quantile for reference.

## `opentsense/estimate/dynamic.py`

### Module

Causal per-slot power estimation from sparse temperature readings (G79): plant identification by ERA, and two
estimators that share one power prior and one observation model, an augmented-state Kalman filter and a
quasi-static Bayesian inverse.

Time convention (G79 draft, "Time conventions"): with slot length dt and zero-based k, the input u[k] acts on
[k dt, (k+1) dt) and the reading y[k] is taken at (k+1) dt, so

    x[k+1] = A x[k] + B u[k],    y[k] = C x[k+1] + v[k].

States and readings are deviations from ambient. Inputs are power-basis coefficients c (P_bins = D c), so the plant
is identified, and estimates are made, in coefficient space; scoring maps back with the basis. A first-order sensor
lag is part of the identified plant when the identification responses were taken at the lagged sensors.

### `markov_from_steps`

Markov parameters (K, p, m) from step responses S (K, p, m), S[k] = reading at slot k for a unit input held
from slot 0 on, so S[k] = h[0] + ... + h[k]. A first row of exact zeros is the t = 0 sample, one slot early:
refused, since ERA would absorb the shift into a plausible stable plant.

### `era`

Eigensystem realisation of order `order` from Markov parameters h (K, p, m), with `rows` block rows and the
rest of h as columns. Raises ValueError if `order` exceeds the Hankel matrix's numerical rank (a kept singular
value below rank_tol times the largest), the realisation is not stable (spectral radius >= 1), or one Hankel
matrix would exceed max_bytes (the SVD needs about four such arrays): truncate h to the identification horizon
and check the tail and steady gain on held-out responses instead.

### `PowerPrior`

Train-fitted power basis D (bins, r) with orthonormal columns, coefficient mean mu (r) and covariance S
(r, r), and a mean-reverting process c[k] = mu + phi (c[k-1] - mu) + w with phi = exp(-dt / tau), which keeps
the stationary covariance S.

### `PowerPrior.fit`

From train bin powers (N, bins): an orthonormal basis of the train mean and the rows of `keep` (q, bins),
e.g. the rail rows, so the mean and every rail total of a projected power are exact; then the leading
principal directions of the train variation in the complement of that span, up to `rank` columns in all;
and the coefficients' mean and covariance. Raises ValueError if the fixed directions are dependent or
number more than rank, or if the complement has fewer than the remaining columns above rank_tol.

### `_gaussian_update`

Posterior of a Gaussian (mean, cov) after y = H z + v, v ~ N(0, diag(noise_var)). Joseph form: it stays
positive semi-definite when an observation is nearly exact (a rail total near zero has a tiny 2% error).

### `_slots`

Per slot: the observation vector and its noise variances, the temperatures (K, p) then, when given, the rail
totals (K, q) with standard deviations rail_std (K, q). rail_std is the meter's stated error, not a function
of the true total. Every value must be finite: one NaN would poison the Kalman state for all later slots.

### `KalmanEstimator.run`

Coefficient estimates (K, m); slot k uses readings and rail up to slot k only. x0: the thermal state at
t = 0 (default ambient), given to every arm alike.

### `QuasiStaticEstimator`

Each slot on its own: the prior N(mu, S) conditioned on the readings through the steady response
C (I - A)^-1 B, as if the stack had settled at that slot's power (G44's steady Bayesian inverse).

## `opentsense/estimate/fault.py`

### Module

Sensor fault check for the Gaussian field model: predict each sensor from the others and drop one that disagrees.

    loo_z(gf, S, y, noise)            -> (B, m) z of each reading against its prediction from the other m - 1 sensors
    threshold(alpha, m)               -> two-sided Bonferroni z for m sensors: under the model a healthy case exceeds
                                         it on any sensor with probability at most alpha
    repair(gf, S, y, noise, z_max)    -> (field means (B, n), dropped sensor per case or -1)
    offsets(gf, S, y_cal, noise)      -> (m,) each sensor's fixed offset (K), estimated from calibration cases without
                                         true temperatures; subtract it from later readings. A fault already present
                                         during calibration is folded into its offset.

Offsets: the leave-one-out prediction is linear in the readings, pred_i = a_i + sum_j W_ij y_j, so offsets o shift
each sensor's mean residual by ((I - W) o)_i: one sensor's offset also shows in the residuals of the sensors it helps
predict. offsets() solves (I - W) o = mean residual by least squares, dropping singular values below 1% of the
largest: an offset pattern the field model could explain as heat is not identifiable, and is left at zero (the check
cannot see it either). One pass without the solve leaked a 30-sigma offset into its neighbours at up to 0.4 of its
size, enough to raise false alarms by itself (tests/test_fault.py).

## `opentsense/estimate/field_model.py`

### Module

Gaussian model of a temperature field and its posterior given a few point sensors.

The prior is fitted to training fields: mean mu and covariance C = Phi diag(lam) Phi^T + diag(resid), where Phi holds the
leading r eigenvectors of the empirical covariance and resid is the per-pixel variance the r modes leave out. With r equal
to the covariance's rank this is plain Gaussian conditioning (kriging) on the empirical covariance; with smaller r it is
Bayesian gappy POD.

A reading at sensor pixels S is y = T[S] + e, e ~ N(0, noise^2 I). The truncation residual at the sensors is treated as
independent noise (variance resid[S]); that is exact for r = rank and an approximation otherwise, which the conformal step
in `calibrate` then corrects for.

### `GaussianField.fit`

fields: (N, n) array, or an iterable of (b, n) chunks. Up to GRAM_MAX pixels the chunks stream into the
n x n Gram matrix (any N); above it they are stacked and the modes come from a thin SVD of the centred
fields, O(N^2 n) time and O(N n) memory, since an n x n covariance of a large stack does not fit in RAM.

## `opentsense/estimate/icthermbench.py`

### Module

Read-only access to IC-ThermBench S2-S5 steady-state temperature fields (Day333/ThermalBench, arXiv 2608.23977; data
CC BY 4.0), with the benchmark's own index split and a case (package) label per sample.

Only the output temperature is read. A sensor measures temperature, so the inputs, whose spatial channels are stored
transposed relative to the output in the released files (Thermo, notes on IC-ThermBench), are not used here.

Split: the benchmark's, reproduced from its loader (no shuffling): the first 80% is train + val (val = its last 10%),
the rest is test. With contiguous cases this makes the test split a different set of packages:
  level2-4: 15000 samples, Case1-10 x 1500; train = Case1-7 and 300 of Case8, val = the other 1200 of Case8,
            test = Case9-10. The case layout is the dataset README's; it is NOT confirmed from the files (chiplet
            footprints and grids vary within each 1500 block).
  level5:   5000 samples, Case16-20 x 1000 (from manifest.json); train = Case16-18 and 600 of Case19, val = 400 of
            Case19, test = Case20. Confirmed: the grid channels change exactly at the 1000-sample boundaries.
Duplicates: level2 holds byte-identical temperature fields across splits (Thermo note of 4 Nov 2026). `duplicate_mask`
marks every sample whose field also occurs at an earlier split (train before val before test).

## `opentsense/estimate/ood_check.py`

### Module

Cross-package out-of-distribution check for sparse-sensor reconstruction on IC-ThermBench.

For one level: fit the Gaussian field on the benchmark's train split, place m sensors, calibrate the bands on the first
half of val, then score
  ID:   the second half of val (packages seen in training: Case8 on level2-4, Case19 on level5), and
  OOD:  each test case (Case9 and Case10; Case20), with duplicates of earlier fields dropped by default.
The readings are the true temperature at the sensor pixels plus Gaussian noise of `noise` K.
Usage: python -m opentsense.estimate.ood_check <level> <out.json> [--m 16,32] [--rank 64] [--noise 0.1] [--alpha 0.1]
       [--methods qdeim,greedy_a,greedy_d,uniform,random] [--keep-duplicates]

### `run_loco`

Leave one case (package) out: for each case, fit on every other case, calibrate on a random 10% of those, and test
on the held-out case (fields byte-identical to any training or calibration field dropped). The ID row tests on a
further random 10% of the other cases, disjoint from fit and calibration.

## `opentsense/estimate/placement.py`

### Module

Sensor placement on a fitted GaussianField. Every function returns flat pixel indices, best first, drawn from
`allowed` (a boolean mask over pixels, default every pixel), with no repeats. greedy_a can start from sites already
placed (`start`, kept first as given, inside `allowed` or not); only the sites it adds come from `allowed`.

- qdeim:    QR with column pivoting on the leading modes (Drmac and Gugercin, SIAM J. Sci. Comput. 2016); beyond the
            number of modes it continues with greedy_a.
- greedy_a: A-optimal greedy: each step adds the sensor that most reduces the summed posterior variance of the field.
- greedy_d: D-optimal greedy: each step adds the sensor with the largest predictive variance over its noise, which
            maximises the log-determinant of the coefficient information (and the mutual information of a Gaussian).
- uniform_grid, random_sites: baselines.
`place` runs any of them by name.

## `opentsense/estimate/regularise.py`

### Module

Tikhonov inversion of a linear forward model with the regularisation parameter chosen per case (G77).

The problem is b = H x + e, e ~ N(0, sigma^2 I), solved about a prior mean mu:

    x(lam) = mu + argmin_z ||H z - (b - H mu)||^2 + lam ||z||^2

With the SVD H = U S V^T the solution and every quantity a parameter rule needs are sums over the singular values
with filter factors f_i = s_i^2 / (s_i^2 + lam), so all rules are evaluated on a log-spaced lambda grid at once.

Rules (each returns one lambda per case):
- gcv: generalised cross-validation, ||r||^2 / (m - dof)^2; needs no noise level.
- upre: unbiased predictive risk estimator, ||r||^2 + 2 sigma^2 dof - m sigma^2.
- discrepancy: the largest lambda with ||r||^2 <= m sigma^2 (Morozov).
- lcurve: the corner of (log ||r||, log ||x - mu||), as the point of largest curvature (Hansen).
- oracle: the lambda with the smallest error against a known truth; for evaluation only, never inside an estimator.

### `curves`

Per case and lambda: squared residual, squared solution norm (about mu), and degrees of freedom.

b: (N, m) data with the prior mean's prediction already removed. Returns res2 (N, L), xn2 (N, L), dof (L,).

## `opentsense/estimate/sensor.py`

### Module

On-die temperature sensor model: what a real sensor reports for a true temperature (goal 12).

    reading = quantise(T + offset + gain * (T - T_TRIM) + noise, step)

`offset` (K) and `gain` (relative slope error) are drawn once per sensor of one chip, so they are fixed across every
reading of that chip; `noise` is drawn per reading. Temperatures are absolute (K); a rise-only caller adds its
ambient first. Sampling: `sample` reads a transient field at every `period_s` (zero-order hold, the last sample
until the next), which a steady case does not need.

Correlated offsets (goal 17): process variation is smooth across a die, so neighbouring sensors share part of their
offset. `Chip.draw(..., corr=Correlation(...))` splits each sensor's offset variance into an independent part and a
share drawn from a zero-mean Gaussian field on the die with squared-exponential covariance of length `length_mm`;
dies are independent (each comes from its own wafer). The total 1-sigma offset stays the profile's. The smooth
field is drawn from a child generator (rng.spawn), so the chip's later per-reading noise is the same stream with or
without `corr`; without it the draws are exactly those of the independent model.

Profiles (offset and gain as 1-sigma; values graded B, from published sensors, not one product). offset_K is the
cited whole-range figure and the gain term comes on top of it, so a profile is somewhat worse than its cited class
(a conservative choice):
- bjt_trimmed: BJT sensor after a one-point trim, +-0.4 K (3 sigma) over -40..125 C in 22 nm (TU Delft, JSSC 2025);
  sigma 0.13 K, gain error 0.1%, 0.0625 K steps (a 12-bit-class code), noise 0.02 K.
- ring_osc: ring-oscillator sensor after a one-point trim, about +-1.5 to 3 K (survey in Sensors 24(11), 2024,
  PMC11154328); sigma 1.0 K, gain error 1%, 0.25 K steps, noise 0.1 K.
- dts_1c: a production digital thermal sensor read through its 1 K register (Linux coretemp: 1 C resolution); its
  accuracy is several K and generation-dependent (Intel 45 nm: -5/+10 C near 90 C, as quoted by Tom's Hardware,
  graded C), so sigma 2.0 K, gain error 2%, 1 K steps, noise 0.1 K.
- ideal_gauss: G84's model (exact temperature plus N(0, 0.1 K)), for comparison.

### `Profile.total_sigma`

The datasheet total a user would enter for readings around temperatures T_abs (K): offset, gain at the rms
distance from the trim point, quantisation and noise, in quadrature.

### `sample`

Zero-order hold on sorted times t_s (n,) of a field T (n, ...): the sensor samples at t0 + k period (the first
time step at or after each instant, to rounding) and holds it. Where no sample has been taken yet (before t0, or a
sample instant before t_s[0]) the reading is NaN.

## `opentsense/estimate/sensor_circuit.py`

### Module

A temperature sensor whose error comes from its simulated circuit (goal 18, G106), not a datasheet class.

    reading = quantise(T + error_corner(T) + droop_corner x squeeze_mV + noise, step)

Each chip comes from one process corner (TT, SS or FF, drawn per chip with equal odds: ASSUMED, no foundry
distribution is public), and every sensor of the chip shares it. `error_corner(T)` is the trimmed sensor's error at
that corner (`gates/g106/dry/derive.py`: a one-point trim at 85 C against the TT curve), interpolated linearly in
temperature over the swept 0-125 C and held at the ends. `squeeze_mV` is the supply squeeze (VDD drop plus VSS rise)
at the sensor; `droop_corner` is the reading's rise per mV of squeeze, the slope linearised at the trim point (right
for squeezes of a few mV; the 1% read-back grows faster). A regulated sensor has no squeeze term. Step and noise are
the readout's (ASSUMED, G102's ring_osc values). Temperatures are absolute (K).

### `CircuitProfile.total_sigma`

What an estimator is told: the rms over corners (equal odds) of the systematic error at temperatures
T_abs (plus the squeeze term, if any), quantisation and noise, in quadrature.

## `opentsense/estimate/sensor_spice.py`

### Module

Temperature sensors simulated as circuits in ngspice (goal 18), with the models in the image (power.leak).

    ring(kit, corner, vdd, temps_C, stages=RING_STAGES, load_F=RING_LOAD_F) -> {T_C: period (s)} or {"failed": ...}
    dvbe(corner, temps_C, ratio=DVBE_RATIO, i_A=DVBE_I_A)                    -> {T_C: dVBE (V)} or {"failed": ...}

ring: a ring oscillator of `stages` minimum inverters (ASAP7 INVx1 RVT at 0.7 V nominal; IHP sg13g2_inv_1 at 1.2 V),
each node loaded by load_F (ASSUMED wiring), started from alternating node levels (uic); the period is the mean
of cycles 7-10, and must agree with cycles 4-7 to RING_SETTLED (a harmonic mode or a start-up still settling
fails). Its frequency falls with temperature and depends on supply and process corner: a ring-oscillator sensor
reads temperature through that curve.
dvbe: the IHP SG13G2 npn13g2 pair of a PTAT sensor, two transistors biased by ideal currents i_A and ratio x i_A;
dVBE = (kT/q) ln(ratio) for an ideal device, so its deviation from that line is the circuit's own error. The bias
circuit (and so its supply sensitivity) is not modelled.

## `opentsense/estimate/trace.py`

### `SlotGrid`

A filter slot of length dt and m equal solver rows of length step.

Row zero ends at step. Slot k ends at (k+1)*dt, on row m*(k+1)-1, as in
`gates/g94/solve.py::on_grid`. For one map per row, run the solver with
transient=(step, step) and one power map per row.

### `gather_sites`

Extract (n_rows, n_sites) in site ID order from runner fields {die: (n_rows, ny, nx)}.

As in G84, each ID is a row in sites, with (die index into dies, y row from
the lower edge, x column). Temperatures keep their input units. For runner
maps in absolute K, subtract the stack ambient from the gathered values
before applying the lag.

### `read_tmap_sites`

Read selected (y, x) cells of one 3D-ICE Tmap file without materializing the field.

Use the same lower-edge rows, whitespace-separated values and `%` comments as
`to_3dice.read_tmaps`. Require exactly the planned number of complete maps.

### `sensor_lag`

Lag (n_rows, n_sites) temperatures by holding each solver row-end rise over its row.

initial_rise is the sensor state at t=0, scalar or one value per site.
Ambient is 0 K rise. tau=0 is the instantaneous sensor limit.

### `sample_temperature`

Return one noisy temperature-rise reading per completed slot and site.

rng is the caller's temperature-noise child Generator. Both arms should
use the same returned readings.

### `rail_observation`

Return rail and rail_std, both (n_slots, n_dies), in W.

The synthetic meter uses 2% of the true total for its draw. The filter gets
the same caller-supplied stated error in every slot, one value per die.
Use a separate rail-noise child Generator and share both outputs across arms.

### `slot_power`

Return slot-average W from contiguous piecewise-constant windows.

window_edges gives seconds from zero and covers whole slots to roundoff: form it as integer cycle
indices times the cycle period, not a cumulative sum of durations (that drifts past the check).
Each row of window_power applies from its left edge to its right edge.
Trailing dimensions (such as die and bin) are preserved.

## `opentsense/estimate/workload.py`

### `program_trace`

Build alternating active and sleep phases and integrate the retained slots.

Every active phase starts at the program's first power row and repeats in
order. Sleep phases replay the supplied G81b sleep maps in their recorded
order. Indices are zero-based timeline rows in the program or in idle,
selected by source_window_sleep. Solver state carries across phases.
