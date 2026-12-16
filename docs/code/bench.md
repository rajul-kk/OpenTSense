# `opentsense/bench/` code notes

Moved from the docstrings on 24 Nov 2026; the code keeps a one-line summary of each.

## `opentsense/bench/__init__.py`

### Module

Benchmark scorer (G84): a frozen case set, an estimator interface, metrics from protocol.md, one command to score.

python -m opentsense.bench.score CASES.npz --estimators average,field_model,bayes_power --out DIR

## `opentsense/bench/cases.py`

### Module

Case-set format for the benchmark (protocol.md section 2).

One .npz file holds a whole case set:

| key | shape | meaning |
|---|---|---|
| T | (N, D, ny, nx) | true temperature rise above ambient per die (K), on the stack grid |
| P | (N, D, nb) | true power per die and bin (W); optional |
| readings | (N, m) | sensor readings (K), noise already added |
| sensors | (m, 3) int | (die, row, col) of each sensor; row = y index from the die's lower edge |
| noise_K | () | sensor noise standard deviation |
| split | (N,) str | train, cal or test |
| group | (N,) str | grouping unit (workload family x design); a group never spans splits |
| tag | (N,) str | seen-group, unseen-workload, unseen-design or unseen-stack |
| dies | (D,) str | die names, stack order |
| buried | (D,) bool | die is buried (reported separately) |
| cell_um | () | grid pitch (um), for hotspot distance |
| R | (D * nb, D, ny, nx) | response of each power bin, K per W; optional (the stack knowledge an estimator may use) |
| stack_id | () str | |

An estimator sees the train split in full, and only `Public` (readings, sensors, noise, R, shapes) for the cases it
predicts.

## `opentsense/bench/estimators.py`

### Module

Estimator interface and the first entries.

An estimator has `name`, `fit(cs, idx)` (it may read everything about the training cases idx) and
`predict(pub)` -> {"T": (n, D, ny, nx), "P": (n, D, nb) or None}, where `pub` is `cases.Public` for the cases to score.

### `FieldModel`

`estimate.field_model.GaussianField` on the stacked die fields: Gaussian prior from training fields, conditioned
on the readings. Temperature only.

### `FieldModel.__init__`

`gf`: a GaussianField already fitted on the same training fields, reused instead of refitting (the fit
reads only the training fields, not the sensors or readings); fit checks it against them.

### `LinearPower`

Shared set-up for estimators that recover binned power through the linear forward model and map it back to
temperature with R: training-mean power mu, R flattened to (D*nb, D*ny*nx), and H = R at the sensor cells.

### `BayesPower`

Cross-die Bayesian power recovery (as G42/G73): Gaussian prior on the binned power from the training cases,
linear forward model H = R at the sensor cells, posterior mean of the power, temperature = R applied to it.
Needs P and R in the case set.

### `Tikhonov`

Regularised inversion about the training-mean power (G77): p = mu + argmin ||H z - (y - H mu)||^2 + lam ||z||^2,
with lam chosen per case by `rule` (gcv, upre, discrepancy, lcurve; see estimate.regularise). Unlike bayes_power it
uses no training covariance, only the mean. Needs P and R in the case set.

reference: what the readings are compared with. "model" is H mu, the model's prediction for the mean power; any
error the binned model makes at the sensors stays in the data. "readings" is the training cases' mean readings,
which carry the model's fixed error at each sensor, so only the case-to-case part remains (G77's lead).

### `Tikhonov.__init__`

sigma_scale: the noise level the rule is told, as a multiple of the true one (G77's wrong-sigma runs);
GCV and the L-curve do not use it.

### `Inverted`

Deliberately wrong (G84 bar (b)): bayes_power with the sign of its update flipped, p = mu - G (y - H mu).
Its error is about twice the prior's wherever the right update helps, so it must score worse than `average`.
(Feeding another case's readings was tried first in the unit test and is not reliably worse than the average:
a donor case can sit closer to the truth than the training mean does.)

## `opentsense/bench/learned.py`

### Module

G110 estimators: learned maps from the readings (ridge, MLP) and the Ledoit-Wolf power prior.

Kept out of `estimators.py`, whose sha G104/G107/G108 pin. Score them with `score(..., estimators=NEW)` or by name
through `REGISTRY` here. sklearn is imported inside the fits: the package does not declare it.

### `BayesRef`

bayes_power updated about the training cases' mean readings instead of H mu, so the binned model's fixed error
at each sensor (up to 2 K on g71's 10 x 10 bins, an open check) is not read as power. G77's `reference="readings"`
applied to the Bayes posterior.

### `ReadingsMap`

Learned map from the readings to the flattened [T, P] of the training cases. Each config in `grid` is scored by
grouped 5-fold CV inside train on the sum of the T and P squared errors, each block divided by its training
variance; the best config is refitted on all of train. Subclasses give `grid`, `_fit` and `_apply`.

### `RidgeMap`

Ridge regression on the standardised readings. A fixed `alpha` replaces the CV grid: `ridge_map_a10000`, the
grid's top, is the over-smoothed near-miss control.

### `MLP`

Two hidden layers (sklearn MLPRegressor) from the standardised readings to the principal components (99.99%
energy, one common scale) of the variance-weighted targets. Grid: width x weight decay, fixed before any cal number.

## `opentsense/bench/metrics.py`

### `bootstrap_diff`

Group bootstrap of mean-over-groups(median a) - mean-over-groups(median b), paired by case.
Returns point estimate, 95% interval and the two-sided bootstrap p, 2 min(P(d <= 0), P(d >= 0)).

## `opentsense/bench/readings.py`

### Module

A case set read by other sensors: new sites, a sensor profile, one chip.

    with_sites(cs, sensors)                         -> the case set with sensors (m, 3) = (die, row, col), no readings
                                                       and no noise (NaN), for with_sensor to fill
    ambient_K(cs)                                   -> the ambient of the case set's stack config (K)
    with_sensor(cs, profile, chip_seed, salt=102, corr=None)
                                                    -> its readings replaced by one chip of a sensor profile
    read_chip(cs, profile, chip_seed, salt=102, corr=None)
                                                    -> (that case set, the sensor.Chip that read it)
    read_circuit(cs, name, profile, chip_seed, salt, squeeze_mV=None)
                                                    -> (the case set read by a circuit sensor, the chip's corner)
    subset(cs, cols, profile)                       -> a read case set keeping only sensors `cols`, same draws
corr: None (independent offsets, G102's model) or (share, length_mm), sensor.Correlation at the sensors' positions.

with_sensor is G102's `gates/g102/readings.py` (which stays as run) moved here so later gates share it; with the
default salt it reproduces G102's readings exactly. Every case (train, cal and test: one chip) is read by the same
sensors at ambient + rise (ambient from the case set's stack config), and the readings are returned as rises.
noise_K, what the estimators are told, is the profile's datasheet total (`sensor.Profile.total_sigma`) over the train
split's sensor temperatures only, so nothing from the scored cases reaches the estimators. Each (salt, profile, chip)
has its own generator, so readings do not depend on which other profiles or chips exist.

### `read_circuit`

A sensor_circuit.CircuitProfile `profile` (called `name`, which keys its generator), one chip at a corner drawn
from that generator. squeeze_mV: None (a regulated sensor) or (N, m), the supply squeeze at each sensor in each
case. noise_K is the profile's total over the train split only, squeeze included.

### `subset`

The case set read by only the sensors `cols` of an already read chip: the same per-sensor errors and draws,
so site sets compared on one chip differ only in which sensors are read. noise_K is recomputed as read_chip
does, over the train split's temperatures at the kept sensors.

## `opentsense/bench/score.py`

### Module

Score estimators on a case set with one command.

    python -m opentsense.bench.score CASES.npz --estimators average,field_model,bayes_power --out DIR [--split test]

Fits each estimator on the train split, predicts the scored split, and writes DIR/result.json (summaries per die and
test tag, comparisons against the average baseline), DIR/per_case.npz and DIR/manifest.json.

### `score`

`estimators`: optional {name: Estimator} used instead of a fresh REGISTRY[name]() (e.g. one holding a fit
shared across case sets with the same training fields); fit is still called on this case set.

`score.py`, `metrics.py`, `thermal/response.py` and `power/maps.py` are pinned by sha256 in the frozen gates'
`pins.json` (F51, F55, F68, F72) and called by their runners, so they stay byte-identical; new scoring code goes in
`report.py`, `batch.py` and `thermal/native.py`.

## `opentsense/bench/report.py`

    opentsense-score CASES.npz --out DIR [--estimators a,b] [--split test] [--n-boot 10000]
    python -m opentsense.bench.report ...   (the same)

`bench.score` with two additions, its own numbers unchanged (tested): names also resolve in `learned.REGISTRY` (the
learned estimators; scikit-learn needed only for `bayes_lw` and the MLPs: `pip install .[learned]`), and EXTRA is
added to per_case.npz and every summary: `max_err_K`, the largest cell error on the die, and `peak_rel`, the peak
error over the true peak rise (T is a rise above ambient). `python -m opentsense.bench.score` stays as frozen G84
calls it, without them.

## `opentsense/bench/batch.py`

    opentsense-batch TRAIN.npz CASES.npz [CASES.npz ...] --out DIR [--estimators a,b] [--split test] [--seen-groups]

Fits each estimator (default: every name in `learned.REGISTRY`, which needs `pip install .[learned]`) once on TRAIN's
train split, then scores the split of every case file and writes one table, DIR/table.csv: file (the path as given),
tag, die, estimator, metric (METRICS + EXTRA), mean_group_median, mean_group_p90, groups, seen_groups. A case file must share
TRAIN's grid, sensors, dies and cell size, its power bins when both have power, and its R when TRAIN has R (the fits read them), and hold the scored split, or it is refused; so is a file whose scored groups are TRAIN train groups (CaseSet checks disjointness only within one file), unless --seen-groups, and seen_groups counts them per file; a path given
twice is refused. Built for the fresh tier's single Part 3 scoring (a7 E3; one tag per file, scored with itself as TRAIN, F74).

## `opentsense/bench/smoke.py`

    python -m opentsense.bench.smoke

End-to-end check in one command: 40 cases (8 groups, 2 x 2 power bins per die) on G71's stack, solved natively on
G71's captured PACT matrix (`thermal.native.solver`), scored by `bench.report` with average, field_model,
bayes_power and ridge_map. Prints two sha256s of values rounded to 1e-6 (so the BLAS thread count does not change
them): `case_sha256` over the case set's T, R and readings, and `score_sha256` over every estimator's mean group
median of every metric, per die, on the `all` tag (other case fields and summary statistics are not in either).
`tests/test_smoke.py` pins them (run with `OTS_SMOKE=1`; about 2 min, most of it the sparse factorisation).
Needs `gates/g71/runs/main/3d/operator/pact.A.npz`, which is not committed: it comes from G71's run (the test skips
without it).

## `opentsense/bench/tiling.py`

Native-scale power maps (a8): a grid of real-size cores, each running its own window, placed on a die map.
`core_maps` turns F54's parsed windows (`keys`, `dyn`, `leak`) into per-program window maps; `place_cores` puts an
n x n grid of them at a pitch on the die, with seeded window offsets and a seeded idle share. It is F54's
`dry/floorplan.py` code as pure functions and reproduces F54's maps bit for bit (all 400 G71 cases, both arms,
5 Dec). For the TPU (G100: one 32 x 32 map per workload) each workload is a one-window program.

### `set_totals`

Replaces named instances' total power in a report (column 3; the other columns become 0), e.g. CVA6's eight
`fakeram7` macros at CACTI power instead of fakeram's flat 3.09 mW each (F55; a8 N4). Equal to F55's
`dry/maps.replace_macros` (tested). Kept here, not in the pinned `power/maps.py`. Limit: CACTI is run at 22 nm and
scaled to 7 nm by an unsettled factor (F55's five arms), and the macros' internal layout is not modelled, only their
total at their placed location.
