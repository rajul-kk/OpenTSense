# F74 registration (15 Dec 2026: written after the leakage tier's dry runs, before any fresh test row is scored)

### F74: Do the estimators hold up on a fresh sealed tier of new programs, hotspots, stack and design? (RQ3, held-out test)

- **Question.** Are the estimators no worse on the fresh tier than on the development-tested tags? The fresh tier
  holds 8 new BEEBS programs, new hotspot zones, a new geometry, and a new layout with native power maps, all read by
  an unseen sensor chip, with leakage-temperature feedback at 85 °C. Draft: `draft.md`. Protocol: `protocol.md` §5
  "Fresh-tier pass bars" (decided 5 Dec by the student).
- **The tier.** 16 case files in `cases_leak/` (4 tags x 4 sensor profiles), the leakage rebuild of the linear
  `cases/` (D14, D16, D17; the linear files are not scored). Each has 240 train rows and 160 test rows (8 groups of
  20), and is read by chip 7403. Physics (draft "Leakage tier"): G95's ASAP7 LVT ibex leakage curve, scaled to 2.7% of
  each die's mean train-row dynamic power at 85 °C and spread uniformly over the die; the operating point solved on
  the 200-bin operator and certified by `runaway.classify`; truth T = linear field plus leakage field, true power
  P = dyn + leak; ambient 358.15 K for the loop and the reads. Case hashes: `cases_leak/build_leak.json`
  (`case_sets_sha256`). No test row has been fitted, predicted, scored, printed or plotted.
- **Scoring.** `evaluate.py`, run once. Every registry estimator is fitted on the file's train rows and scored on its
  test rows, buried die; the statistic is the mean over groups of each group's median (protocol §4). `mlp_3seed` is
  the mean of the three MLP seeds' group medians (F54). `average`, `inverted`, `ridge_map_a10000` and the single MLP
  seeds are reported (their group medians, with every estimator's, in `result.json` `group_medians`) but get no
  verdict (D8), leaving 18 estimators per tag.
- **Main bar (non-inferiority, D9-D12, D21).** Per estimator, primary metric (peak error, power error), tag and
  profile, the gap is fresh minus matched development reference: development-tested g71 sets behind the same 240
  train rows, read by the same chip and fitted the same way, rebuilt on the leakage physics (`dry/leak/devref.json`).
  Groups are resampled with replacement within each side, 10,000 resamples, seed 0. A cell passes if the upper end
  of the two-sided 90% interval is below the margin:
  - fresh-workload, fresh-stack, fresh-all (reference g71 unseen-workload, 9 groups): peak max(0.40 K, 3x the cell
    floor SD); power max(0.06, 3x the cell floor SD) (D11).
  - fresh-hotspot (reference g71 unseen-hotspot, 8 groups): peak max(1.75 K, 3x the cell floor SD); power
    max(0.08, 3x the cell floor SD) (D12).

  The floor SD is the cell's SD over 3 group-fold seeds on the file's train rows (D5; `dry/leak/floor_{a,b}.json`;
  fresh-hotspot takes fresh-workload's, as it has the same train rows). The owner kept D11 and D12 unchanged for this
  tier (D21: "yes for D11/D12"). An estimator passes a tag only if every profile and both metrics pass
  (`field_model`: peak error only).
- **Reported beside it.** Each verdict-bearing estimator other than the baseline itself is compared with the best
  classical baseline, fixed on the development
  reference (`dry/leak/best_classical.json`): the paired Wilcoxon test on group medians and the group bootstrap 95%
  interval (10,000, seed 0). This table is descriptive, with no multiple-comparison correction and no verdict (D13):
  with 8 test groups the smallest exact Wilcoxon p is 2/2^8 = 0.0078, so a Holm family of more than 6 tests could
  reject nothing.
- **Coverage.** Per file, `ridge_map`'s `dwr_pool` band at α 0.10 is calibrated on 4-fold out-of-fold errors over
  the 12 train groups (F46's run), averaged over seeds 0-2. Pass if coverage >= max(0.75, 0.90 - sqrt(0.09/8) - 3 x
  the dry SD), which is 0.75 to 0.79 here (`dry/leak/coverage.json`, 6 folds on train rows; fresh-hotspot takes
  fresh-workload's SD). `ctrl_median` must stay under the level, else that file's coverage is INCONCLUSIVE
  (`pass` null in `result.json`).
- **Seen before registering.** Train rows only for the fresh files; open development sets for the reference. The dry
  scripts load each fresh file whole (`CaseSet.load`), so test rows were in memory and hashed with the file, but never
  fitted, predicted, scored, printed or plotted (draft "Noise floor"). All
  from `dry/leak/`, with the linear tier's (`dry/`) beside them:

  | Check | Linear tier | Leakage tier |
  |---|---|---|
  | Development-against-development cells failing at D11, unseen-workload both ways (`aa.json`) | 104 of 312 | 104 of 312 (52 peak, 52 power) |
  | Median no-gap pass chance per cell, unseen-workload at D11 (`power.json`) | 0.840 / 0.762 | 0.832 / 0.773 |
  | Median no-gap pass chance per cell, unseen-hotspot at D12 (`power.json` SEs) | 0.789 / 0.798 | 0.792 / 0.799 |
  | dwr_pool coverage on train rows, 12 files (`coverage.json`) | 0.917 first file | 0.917 to 0.951; ctrl_median 0.467 to 0.554 |
  | Best classical, unseen-workload ideal_gauss peak (`best_classical.json`) | ridge_upre 0.288 K | ridge_upre 0.288 K |

  Build (`build_leak.json`, train rows only): smallest runaway scale 7.16x (fresh-workload, fresh-hotspot), 7.12x
  (fresh-stack), 34.0x (fresh-all); median leakage share of power 5.5% (3.3% fresh-all). The bin operator's median
  error against true bin means is below 0.3 K on the first 20 G109 g71 train rows (`tests/test_f74_leak.py`).
- **Caveats.** One chip (7403) per profile: the verdicts hold for that chip's offsets and gains. The percentile
  bootstrap is somewhat liberal at 8 groups a side (about 0.07, not 0.05, in a Gaussian simulation that is a scratch
  check, not a record: unverified, draft "Development reference"). The fresh-stack and fresh-all references
  are nearest matches, not twins (D10). A third of development-against-development cells fail (`aa.json`), so a FAIL
  on one estimator-tag is weak evidence of a real gap; the per-cell table is the result, not the pass count. Leakage
  is a uniform per-die share (D16), not a per-cell map. `fresh-all`'s native maps already hold OpenSTA's library-corner
  leakage (median 0.06% of Ibex window power on F54's windows, `gates/f54/runs/main/windows.npz`, the 8 new programs'
  windows not measured; 0.8-1.3% of TPU power on W1-W3,
  `gates/g100/runs/tpu-800/result.json` `leak_share`), so on that tag the "dynamic" power the G95 leakage is scaled
  to and added on includes this small temperature-independent part (the G71 tags' TPU maps were not checked for it).
- **Validity (INVALID, not FAIL).** Any of these makes the run INVALID:
  - a case file's sha256 differs from `build_leak.json`;
  - a pinned file differs (`scripts/check_pins.py`);
  - a non-finite error (except `field_model`'s power, which it does not estimate), calibration residual or
    half-width.

  An INVALID run may be replaced once, after the cause is fixed and recorded; a valid FAIL is never re-run.
- **Prediction (15 Dec 2026, written before the run).** From `power.json`, the chance an estimator passes all its
  cells on a tag at no true gap (the product of its cell chances, treating cells as independent; unseen-hotspot
  recomputed at the D12 margins from its SEs), among the estimators in `power.json` (which has the single MLP seeds,
  not `mlp_3seed`), is above 0.75 only
  for `field_model` (0.97), `ridge_map` (0.91) and the MLP seeds (0.78 to 0.86) on unseen-workload, and at most 0.45
  for every one of them on unseen-hotspot. These use the development reference at the minimum margins; where 3x a
  fresh cell's floor SD is larger (e.g. fresh-stack `ridge_upre` dts_1c power, margin 0.065, `floor_b.json`), that
  cell's chance is somewhat higher. I predict:
  - fresh-workload: `field_model`, `ridge_map` and `mlp_3seed` pass; at most 2 others pass.
  - fresh-hotspot: at most 3 of 18 pass.
  - fresh-stack and fresh-all: at most 3 of 18 pass on each; the new geometry and layout add true gaps the dry run
    cannot see.
  - coverage passes on at least 12 of 16 files, with `ctrl_median` under the level on all 16.
- **Run plan.** One run after Part 3 opens (Mon 18 Jan 2027, `plan.md` timeline; the test set freezes 15 Jan), from `opentsense/`: `python scripts/check_pins.py
  gates/f74/registration.md`, then `python gates/f74/evaluate.py gates/f74/runs/test` (fresh folder) through a
  medium slot. The verdict table is `result.json`'s. Estimated cost: about 16 x 12 min (coverage alone took 637-707 s a file in the dry run, `dry/leak/coverage.json` `wall_s`).
- **Pins.** SHA-256 of the committed LF bytes (binaries raw). The case files are gitignored and checked through
  `build_leak.json`. The stack configs below set the 85 °C ambient the reads used (D17).

| File | sha256 |
|---|---|
| `gates/f74/evaluate.py` | 38523c1263cbe09e452bad4d3853db9c9e9823690e797df2e491494a9d1799e4 |
| `gates/f74/build.py` | 710eba65946dd8d501563967321637ad2fd4ff3be13df17cdc9754b62fe61662 |
| `gates/f74/build_all.py` | e8343d0ecdd51c3285b3bbfcd80340d686703cb51a373a7f546276f8ca23b2e8 |
| `gates/f74/leak.py` | 05fc90e7814f06c9c925f372e954e3bf70013bbdeb26210918ee8208ceed8ddc |
| `gates/f74/dry/aa.py` | e7b06976bc6915e828287ae24d3614d78afb80841f3c48a70492d80187673718 |
| `gates/f74/dry/best_classical.py` | 21d84a086836024d853a9594e281e2c23cbdbc11c0eef2a7eef07a5988845387 |
| `gates/f74/dry/coverage.py` | 9754f42ead57221b5fa0d85ed2b3ca7eab0f01e22bb65d9b63873727ce92a4bf |
| `gates/f74/dry/devref.py` | 3af10bd5333d31f3b8dcb43d0e5aaaa316af00b0c16c764b0095c41b2e55823a |
| `gates/f74/dry/floor.py` | 6a7e03268d52bbd37599f5fcd4afba116c3afa54801622cb617b20c984165bf3 |
| `gates/f74/dry/power.py` | 57146a3aebca6f182dba91ffca6f33accdcec608907dd510e172515ed39c036e |
| `gates/f74/dry/leak/aa.json` | 847dcb88bbde0af7cc2b36f42d1300fba20067444b86611a63f42ea1e2236ed7 |
| `gates/f74/dry/leak/best_classical.json` | de13ac767f57db1a2a8b16185aa7cfd41933ed8ee528facbac38a491a57b90ad |
| `gates/f74/dry/leak/coverage.json` | caffbeae22e7985b7ffc89c68e44108a47256569a30fc2cfb412c1af58cefc77 |
| `gates/f74/dry/leak/devref.json` | ff977a02668edde087f60439ba96a99e2efecb8a8f4c2de47ed30b34487a06fa |
| `gates/f74/dry/leak/floor_a.json` | 80b6d4af28b832abdbde9ddd71b7620c3aa361ebbde8ae7468f9a719a279c14b |
| `gates/f74/dry/leak/floor_b.json` | b243c217b2a12a881dd076a7512033d32bf977bf4aff8b0eaa29268b2a1b934d |
| `gates/f74/dry/leak/power.json` | 59c41a26fb0f7b01d83c1cd821174f02b7656fbf4559a6fd14f4d0618f11d7c9 |
| `gates/f74/cases_leak/build_leak.json` | d022ea1cb95e05fcfcb660e21053f10f1cee40a35fd2d6d47313bd12b9f3308e |
| `gates/f74/cases/build.json` | c51bc2211194f2739fa7d7feb81e47dba36a0fd5024b9ada56513f83f3e17acc |
| `gates/f74/cases/build_all.json` | 435be4524265232aef79fb936d54b163d9758c074072ec7e6250b22afb47ae7f |
| `gates/f46/dry/probe.py` | f7e3c2a51e507ba4f1895297e7859170409b867169a5c3d7f3bef121770277dc |
| `gates/f46/build_cases.py` | c88a4310182d716be0beef4658a338149908f79fd1105841d1ea35fca49d7673 |
| `gates/g109/amend_cases.py` | 50284b7ac9a1d35242291640cafd3750794662a4da85796978e996602d5cc31f |
| `gates/g84/make_cases.py` | 03defb21a0b6d5d8422a5ba5a5ba471ef7bedbe318d8f304e0d55499747f39b4 |
| `opentsense/data/g95_lvt_k0.npz` | 8b4d58d0d928892462e34b450e75fd35ede5536a631d41f5cb55ff741b803913 |
| `opentsense/thermal/electrothermal.py` | f695410e31fa2961f5a6cac872bf71afb3b23103c5787c4afc173af17fe21144 |
| `opentsense/thermal/runaway.py` | fc939f7328172ee07b202d68d67f4f5e7482feee2a0f3e99b3f39934f3e49759 |
| `opentsense/__init__.py` | f4a38e1833ad3fcea97462959c76ea2a877f7aba20e8592166a46f493e43f47c |
| `opentsense/manifest.py` | 01b2e21768af404d400b7332bda5acd49aad96bb0b8ce60919fd2974ecbfe7f4 |
| `opentsense/bench/__init__.py` | ca26efdf01fb1d8d5dc3e439db48ea7a0350f8c55212aa771acdf0a1a1bebfe7 |
| `opentsense/bench/cases.py` | b973b17aa9aa51b5ae3664c1fbfd1f3ec0729bb0430cae64024aa9d744f9b8ae |
| `opentsense/bench/estimators.py` | 28c4ba7a89503810a5fb68d3abb5e91a2d40b3ca45462f2804936808b49fd12d |
| `opentsense/bench/learned.py` | 5ed51be5f04f0dfbf3b6e66dfa9c7970ac4719eaa0be50a64bd41d23085a798d |
| `opentsense/bench/metrics.py` | 55668781b336985affab5b0ebba0f617180c88ff6dc33a245001b28bee157b6e |
| `opentsense/bench/readings.py` | 11ca6e0959d3c542ef190f99a494e22407b58b75ce99fb44cf58d321217a6880 |
| `opentsense/bench/score.py` | 400e2b47e9924601aaec4421a2c99ab95e764fe6fabaebf48fe911d31e5a224f |
| `opentsense/estimate/__init__.py` | 833837b187b586c7f7177ddf5500973a91969cbdae1fdeabb31554c097a43144 |
| `opentsense/estimate/calibrate.py` | e7bca9379531e9398c248d4e62d2fbfdcec51b4b49623900c60fe82612bb3737 |
| `opentsense/estimate/dynamic.py` | 582b7d1698709087578df5470d53acb0ebf096f36f00c6a90f5812713ab840f4 |
| `opentsense/estimate/field_model.py` | 2b372d9d85077c51814a302f968cd8802db33761dfa9dbc2d5d86353fedbde74 |
| `opentsense/estimate/placement.py` | c4af44ca97a2f48905015be8648d15eadf470eacff73ef2f9b52b73a8b844811 |
| `opentsense/estimate/regularise.py` | 9218f80b0d1779d770275224b43ce47d07b316e49fbcd0dd1be1adc0504c68d1 |
| `opentsense/estimate/sensor.py` | 2d8d5c937d1a69cf0e0f38f710b95f4cb55101fb7507ecd7ea778e20b4f824be |
| `opentsense/estimate/sensor_circuit.py` | 0fdf58b3db9adf851e348d972f6dad340b0972c4c14a57500a21914996075787 |
| `opentsense/power/__init__.py` | 614f4ba0e17ec845b53e6e03c34726b0de4c7d045913715ca8aafc3a1cb60c6a |
| `opentsense/power/maps.py` | 07125132c48c2ef9928aed091ee230f0883c34d4b785618756ad82b77e5d2e4b |
| `opentsense/stack/__init__.py` | 91f78ac84806222cc55d781832b0a2a5f10fc90b44691977d254482fd429faaa |
| `opentsense/stack/model.py` | 99d9afbe84ccdea8d0375c593914341535d5907a4f5503327856797932f5a572 |
| `opentsense/stack/to_3dice.py` | b3de296d3f94412f79e711fb05398e3f8d5d41b9a1132a9cbaaa83f51d2bbeff |
| `opentsense/stack/to_hotspot.py` | 90be12152861cd8cdd0ba1e8dd2c5751bbe31e11e09fbe307eb39d483cc8cbbf |
| `opentsense/stack/to_pact.py` | 1385b1434bf579dd4ac27f51d4cb7389b3c48dd8c05b558b3d9cf8869910578a |
| `opentsense/thermal/__init__.py` | ff4e34fbe10eec0a00cac51d5ad7188db2ca2816b59db9e0f61499d487e4a84e |
| `opentsense/thermal/native.py` | 310a65988a2b824d82f9e8b87d1501a81f45c018e5eacc4ad3230b5a6afabb85 |
| `opentsense/thermal/response.py` | b4c90d32765b2be51ab09c7a053351206c5b853aa6beb9f8129e621f87675f00 |
| `opentsense/thermal/run.py` | 90d2dc4601d890451cbf7f6a38f2322fafee5f1ff979a11b7719090bd2cea0d2 |
| `configs/stacks/f74_fresh.yaml` | e5136c4d43b955ab17b5c43247125fe4d9030dd1bd6f0883d42c369ba2db4d4f |
| `configs/stacks/f74_fresh_hot.yaml` | 15ba90f1d6768d3f6dfd2a02780cd9c2f5d5a8519fd8ffdddc99f85836875d4a |
| `configs/stacks/g71_3d_hot.yaml` | 8843ded8c38ac3b66313c627b204052fa147b2189944dff4bf80fe3cdb2f20c9 |
