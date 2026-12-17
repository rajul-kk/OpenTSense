# F48 Draft: cross-corner sensors

Draft, 17 Dec 2026. No bar is set. The bar is the owner's call (owner pick D28: "Draft and dry-run it").

## Question

G109 and G110 read every split of a circuit variant with one chip (`CHIP_SEED = 1` in `gates/g109/variants.py`).
Learned maps therefore calibrate in place: they train on the same chip, at the same corner, that they are scored on.
How much of their accuracy survives on a chip they never saw?

G106 chips differ only by process corner (tt, ss, ff). The model has no within-die mismatch: `sensor_circuit.read`
adds the corner's error curve, then noise and the 0.25 K step. So "an unseen chip" here means "an unseen corner".

## Design

| Item | Choice |
|---|---|
| Stack | G109 g71 parent `gates/g109/runs/gated/g71.npz`, checked against G110's content pin `ad8dcd19...` |
| Rows | Train (240) and cal (80) only. `load_rows` loads the whole parent and hashes all of it for the pin check, then keeps train and cal rows; no test row reaches a reading, a fit or a score |
| Profiles | `ihp_ring` first, `asap7_ring` second. The dvbe profiles are already trimmed, so a trim arm would test nothing new |
| Held-out corner | Each of tt, ss and ff in turn, reported separately and never averaged. tt is the nominal corner with zero error; on ihp_ring at 50 C the corner errors are tt 0, ss -2.14, ff -7.04 K (`gates/g106/dry/derive.json`), so holding out tt or ff asks for an error outside the training corners' range and holding out ss asks for one inside it |
| Estimators | G110's sweep set (`SWEEP_ESTS`: average, field_model, bayes_power, bayes_lw, bayes_ref, ridge_map, mlp). The mlp seed changes with the floor seed (`MLP_SEEDS`) |
| Statistic | Bot-die `rmse_K`, `mean_group_median` over the scored split's groups, tag `all`, from `opentsense.bench.batch`. The cal split has 4 groups, all tagged `seen-group`, so `all` and `seen-group` are equal in the dry run. Four groups is a small base for a group median, and the dry spread does not show group-sampling error |

### Arms

Every arm is scored on the same chip at the held-out corner h. Only the training readings and the told noise change.

| Arm | Training readings | Scored readings |
|---|---|---|
| matched | a chip at h (what G109/G110 did) | the chip at h |
| single_c | one chip at another corner c | the chip at h |
| loco | the two other corners; training groups are split between them by a seeded permutation, so N matches the other arms | the chip at h |
| loco_trim | as loco, with each chip's one-point trim subtracted | the chip at h, its own trim subtracted |

The trim is a readings-only calibration. Each chip reads all 16 sites at uniform ambient (26.85 C) through
`sensor_circuit.read`, with noise and the step included, and the mean of the 16 readings minus ambient is its offset.
No true temperature is used. Both ring curves are already zero at 85 C in every corner (G106's own trim point), so
this is a second trim at 26.85 C, below every site (about 40-94 C on train and cal, from a probe of
`readings._site_T` on the parent; not saved). It removes the corner's error at
ambient, not at the sites, and can make a chip worse where the curve changes sign between the two points.

### Told noise

`CircuitProfile.total_sigma` averages the error over all three corners, so a leave-one-corner-out arm that used it
would be told about the held-out corner. field_model, bayes_power, bayes_lw and bayes_ref read `noise_K` at predict
time from the scored set (`opentsense/bench/estimators.py:59,99`, `opentsense/bench/learned.py:33`); average,
ridge_map and mlp do not read it. So every arm, both in training and when scored, is told the rms reading error over its own training rows only (after the trim, for loco_trim). The matched arm is told
the rms error over training rows at h, which it is entitled to know because it trains on that chip.

### Pairing and floor

The readings of a chip at a given (seed, profile, corner) come from one rng stream that every arm shares. Each arm
is therefore stated as a seed-paired gap to matched at the same held-out corner. The floor seeds vary read noise,
trim noise, the loco group split and the mlp seed together. The floor is the SD over seeds of that paired gap
(`gap_sd`), which is a one-seed SD. A gated run would score one seed (the registered one), so the floor and the
gated statistic have the same aggregation (A31).

### Not byte-equal to G109

The matched arm is the G109 design, but it is not a replay of G109's `p_*` variants. Dropping the test rows and
using new rng streams changes the readings. The draft claims no parity with those records.

## Gated run (if registered)

The same arms, with train rows for fitting and test rows for scoring. The dry script loads and hashes the test rows
for the pin check but draws no reading from them and fits or scores nothing on them.
Disclosure: G110 has already scored those test-row fields under in-place calibration. Their temperatures are not new
to the project, though no cross-corner number on them exists.

## Lints checked

| Lint | What the design does about it |
|---|---|
| A2 | The parent is checked against G110's content pin before use; the row counts kept are fixed (train 240, cal 80) |
| A4 | Every arm is scored on the same rows, die, metric and aggregation; the gap is paired by seed against matched at the same held-out corner |
| A23 | Readings are taken above ambient, as `readings.read_circuit` does; the told noise uses the same convention |
| A26 | The gated run's only new input is the test rows of the same parent, read by the same `load_rows` path with `cal` replaced by `test` |
| A31 | The floor is the seed SD of the paired gap, the statistic the bar would be set on |
| L134 | The dry run scores cal; test rows are dropped after the pin check, before any reading is drawn |
| L57, L76 | Each gap is judged against its seed-paired spread; the proposed bar is checked to be able to fail on the dry numbers |

## Dry results (17 Dec)

`dry/arms.py`, 3 seeds, both ring profiles, G110's sweep set; 1260 rows, 9711 s at 4 BLAS threads under a medium
slot (`dry/out/arms.json`, `dry/out/arms.log`). Tags `all` and `seen-group` give identical numbers. Bot-die cal
RMSE (K), seed mean, with the seed-paired gap to matched in brackets; the die average is 2.98 K in every cell.

ihp_ring:

| Held out | Arm | field_model | ridge_map | mlp | bayes_ref |
|---|---|---|---|---|---|
| tt | matched | 0.09 | 0.10 | 0.10 | 0.46 |
| tt | loco | 0.31 (+0.22) | 0.61 (+0.51) | 0.32 (+0.22) | 2.82 (+2.36) |
| tt | loco_trim | 0.26 (+0.17) | 3.57 (+3.48) | 3.53 (+3.43) | 3.90 (+3.43) |
| ss | matched | 1.40 | 0.09 | 0.10 | 0.51 |
| ss | loco | 1.41 (+0.01) | 0.33 (+0.23) | 0.21 (+0.11) | 0.85 (+0.34) |
| ss | loco_trim | 4.20 (+2.80) | 6.94 (+6.85) | 5.66 (+5.56) | 2.35 (+1.85) |
| ff | matched | 3.96 | 0.08 | 0.10 | 0.47 |
| ff | loco | 4.65 (+0.70) | 0.87 (+0.78) | 1.75 (+1.66) | 4.11 (+3.64) |
| ff | loco_trim | 3.78 (-0.17) | 4.57 (+4.49) | 4.38 (+4.29) | 1.72 (+1.25) |

asap7_ring is small throughout: every loco gap is at most +0.79 K (mlp, ss held out) and field_model's at most
+0.22 K. Full table: `dry/out/arms.json` `summary`.

What the dry run shows:

- In-place calibration hides the corner. Matched learned maps reach 0.08-0.10 K at every corner. That fits their
  learning the chip's offset, though the dry run does not separate an offset from other learned structure.
  On ihp_ring, field_model and bayes_power reach 1.26-3.96 K matched at ss and ff, and at ff field_model does worse
  than the die average (3.96 vs 2.98 K).
- Under loco on ihp_ring, ridge_map and mlp lose 0.11-1.66 K against matched but stay ahead of field_model at ss
  and ff; at tt the better of the two and field_model tie within the floor (bar 1 below). Single-corner training
  is worse: up to +7.20 K (ridge_map, ff held out, trained at tt).
- The trim at ambient hurts in most cells, consistent with where it is taken; it also changes the told noise, so the
  dry run does not isolate the cause. Two trim cells are unstable over seeds: ridge_map, ss held out, gives 3.06 /
  3.22 / 14.54 K (gap SD 6.59 K), and mlp in the same cell has a gap SD of 0.93 K.
- Floor: over all non-matched cells the median seed SD of a paired gap is 0.008 K; under loco, learned-map cells
  reach 0.28 K (mlp, ff held out).

## Proposed bars (for the owner; not set)

Primary profile ihp_ring, held-out corner reported separately, statistic as above on the test split, one
registered seed.

Both contrasts are taken within each seed (the better of ridge_map and mlp in that seed), then summarised as the
mean and sample SD over the 3 seeds (`dry/bars.py`, `dry/out/bars.json`). A gated run scores one registered seed,
so the SD is the floor for that one value.

| Bar | Contrast | ihp_ring tt | ss | ff |
|---|---|---|---|---|
| 1. Learned advantage survives an unseen corner | loco best learned minus loco field_model, must be < 0 | +0.011 (SD 0.076) | -1.206 (0.006) | -3.785 (0.030) |
| 2. Cross-corner cost | loco best learned minus matched best learned, must be <= 0.25 K | +0.225 (0.079) | +0.115 (0.006) | +0.784 (0.024) |

Bar 1 fails at tt on the dry mean, but two of the three seeds pass it there (-0.037, -0.029, +0.099 K): at tt it
is a coin toss inside the floor. Bar 2 fails at ff on the dry mean and in every seed (+0.757 to +0.801 K), and at
tt one seed exceeds 0.25 K (+0.314). Both can fail on the dry data as written. The owner may prefer a per-corner
bar, a margin scaled to the floor, or ss and ff only.
