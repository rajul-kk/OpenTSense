# F77 registration (written 7 Dec 2026, after the dry runs and noise floor, before the gated run)

### F77: Do estimators trained on default activity recover real-activity buried dies worse? (RQ3, model mismatch) · REGISTERED

- **Question.** RQ1 (G75) showed default switching overstates the 7 nm Ibex's power 3.02x and the TPU's 1.63x and
  flattens their maps. Do estimators fitted on a default-activity benchmark recover buried-die temperature and power
  worse on real-activity chips? Draft: `draft.md`.
- **The change.** G84's pilot (`gates/g84/runs/main/host/cases.npz`) with only its 240 train cases rebuilt
  (`build.py`); cal and test cases stay G84's real-activity cases with G84's noise draws. Arms: **linear** (G84
  unchanged), **def_shape** (each case's real block power spread with the default map), **def_full** (default map at
  the default level). Fields are T_dark + Rb @ P_block, Rb from `gates/f76/runs/dry/Rb.npy`.
- **Benchmark caveat.** The results are conditional on the frozen G84 v1 case set. Its CPU power normalisation uses
  the median dynamic power over all programs, test programs included (`gates/g84/make_cases.py`, v1), so train cases
  carry suite-wide scaling. Estimators are still fitted on train rows only.
- **Scoring.** `opentsense.bench.score` (estimators `average`, `field_model`, `bayes_power`; n_boot 1), test split
  (G84's four test programs), buried die, mean of per-program medians (`opentsense.bench.score.means`).
- **Bar (approved by the student):** PASS if, for def_shape against linear, **(1)** field-model RMSE ratio
  >= **2.0** and **(2)** Bayes power-error ratio >= **1.10**. def_full is reported, no bar. Otherwise FAIL.
- **Seen before registering (cal split only).** def_shape / linear: field-model RMSE 8.6x, Bayes power error 1.26x
  (`record/dry_score_cal.json`). Noise floor, 10 shared redraws of the sensor noise (`record/dry_noise_cal.json`):
  field-model 8.45-10.26 (sd 0.58), Bayes power 1.21-1.26 (sd 0.015). The test split has not been scored.
- **Validity (INVALID, not FAIL), checked by `evaluate.py` before the bar (`build.py` also stops on the first two and writes an INVALID `result.json`):**
  - each arm's first rebuilt train case matches a direct solve with the saved PACT operator within 1e-6 K (`PLUMB_TOL_K`);
  - G84's first train case decomposes into the dark field plus Rb times its block power within 1e-4 K and 1e-3
    relative bin power (`PARITY_TOL_K`, `PARITY_TOL_REL`; G84 stores T as float32; dry: 2.0e-6 K);
  - every arm's cal/test rows equal G84's (T, readings, P) and its train rows differ;
  - the linear arm's test means equal G84's recorded test means (`gates/g84/record/result.json`, `reported`) within
    1e-4 relative.
- **Prediction:** PASS (field-model ratio well above 2, Bayes power about 1.2).
- **Run plan.** One run, about 20 min: `python scripts/check_pins.py gates/f77/registration.md` (any mismatch: INVALID, no run), then
  `python gates/f77/build.py gates/f77/runs/test gates/f76/runs/dry/Rb.npy test` (fresh output folder), then
  `python gates/f77/evaluate.py gates/f77/runs/test`. The verdict is `result.json`'s. Record: `record/score_test.json`,
  `record/result.json`.
- **Pins** (sha256 of the committed LF bytes; inputs by file sha256):

| File | sha256 |
|---|---|
| `gates/f76/build.py` | 595c4136fb2d46972fa6feb620653230e5bc37031587ad71cfe545be41b2e2f7 |
| `gates/f76/evaluate.py` | 2753ed0b2ce34c5d8cb6f64fb56744e1843b94cfbd02518ee7a87bd0d001a136 |
| `gates/f76/score_arms.py` | 18fb1540187fea77465c8b33fc4fb0115402387ab9cd6e9991e3778f90d408fb |
| `gates/f77/build.py` | 01c0d3ef3257d71adee65fd14d97053f2f4841faf90262a5488fccf8db3ec381 |
| `gates/f77/evaluate.py` | b8cf2b76f532eb379e876c5ed5cedb2efbb07d642e3613edeaa207cb02b638ed |
| `gates/g84/make_cases.py` | 03defb21a0b6d5d8422a5ba5a5ba471ef7bedbe318d8f304e0d55499747f39b4 |
| `opentsense/__init__.py` | f4a38e1833ad3fcea97462959c76ea2a877f7aba20e8592166a46f493e43f47c |
| `opentsense/bench/__init__.py` | ca26efdf01fb1d8d5dc3e439db48ea7a0350f8c55212aa771acdf0a1a1bebfe7 |
| `opentsense/bench/cases.py` | ba4322c2c4859b2a1aad36aae7ae1e6af8b85da862f02316ad32b4d201b0ebbe |
| `opentsense/bench/estimators.py` | 28c4ba7a89503810a5fb68d3abb5e91a2d40b3ca45462f2804936808b49fd12d |
| `opentsense/bench/metrics.py` | 018e71602d627488ab080f9ef4fbb7e5a8d6c969b13f29a1dc5a8b3e51f3230d |
| `opentsense/bench/score.py` | 400e2b47e9924601aaec4421a2c99ab95e764fe6fabaebf48fe911d31e5a224f |
| `opentsense/estimate/__init__.py` | 833837b187b586c7f7177ddf5500973a91969cbdae1fdeabb31554c097a43144 |
| `opentsense/estimate/calibrate.py` | e7bca9379531e9398c248d4e62d2fbfdcec51b4b49623900c60fe82612bb3737 |
| `opentsense/estimate/dynamic.py` | 582b7d1698709087578df5470d53acb0ebf096f36f00c6a90f5812713ab840f4 |
| `opentsense/estimate/field_model.py` | 2b372d9d85077c51814a302f968cd8802db33761dfa9dbc2d5d86353fedbde74 |
| `opentsense/estimate/placement.py` | c4af44ca97a2f48905015be8648d15eadf470eacff73ef2f9b52b73a8b844811 |
| `opentsense/estimate/regularise.py` | 9218f80b0d1779d770275224b43ce47d07b316e49fbcd0dd1be1adc0504c68d1 |
| `opentsense/manifest.py` | 01b2e21768af404d400b7332bda5acd49aad96bb0b8ce60919fd2974ecbfe7f4 |
| `opentsense/stack/__init__.py` | 91f78ac84806222cc55d781832b0a2a5f10fc90b44691977d254482fd429faaa |
| `opentsense/stack/model.py` | 99d9afbe84ccdea8d0375c593914341535d5907a4f5503327856797932f5a572 |
| `opentsense/stack/to_3dice.py` | b3de296d3f94412f79e711fb05398e3f8d5d41b9a1132a9cbaaa83f51d2bbeff |
| `opentsense/stack/to_hotspot.py` | 90be12152861cd8cdd0ba1e8dd2c5751bbe31e11e09fbe307eb39d483cc8cbbf |
| `opentsense/stack/to_pact.py` | 1385b1434bf579dd4ac27f51d4cb7389b3c48dd8c05b558b3d9cf8869910578a |
| `opentsense/thermal/__init__.py` | ff4e34fbe10eec0a00cac51d5ad7188db2ca2816b59db9e0f61499d487e4a84e |
| `opentsense/thermal/electrothermal.py` | f695410e31fa2961f5a6cac872bf71afb3b23103c5787c4afc173af17fe21144 |
| `opentsense/thermal/response.py` | b4c90d32765b2be51ab09c7a053351206c5b853aa6beb9f8129e621f87675f00 |
| `opentsense/thermal/run.py` | 90d2dc4601d890451cbf7f6a38f2322fafee5f1ff979a11b7719090bd2cea0d2 |
| `scripts/check_pins.py` | 62a94797864ecea9b41b339287b64fdd2c87d11cf57799049b21bff488a0d375 |
| `gates/g84/runs/main/host/cases.npz` | ef8d193c8107f5f77aa2e0f4650d80c70a0392522f57932ddd29362c15a3389e |
| `gates/g84/record/result.json` | 0f532be04de4c3148a971699e894079fc21187aa5ca11bdf1861c2bf772dcad9 |
| `gates/f76/record/leak_ratio.json` | 0eb62d6e893f13be6bedc6b4ed59d4ca4d5cf2a1d986da0aedf7506526ac19b3 |
| `gates/f76/runs/dry/loop.json` | 9edbe7d2286cafbc9c8240231e188ec15ffda06e67b11d55da7f4e93a3099a43 |
| `gates/f76/runs/dry/cases_f50.npz` | 59db02a270094da9a9ecf60efd61c82695f4b2e734102fe8acc568dd59ec67af |
| `gates/f76/runs/dry/cases_f75.npz` | bd2d9d20a5de72f13513744c0d35e7c3de2ef76c0cf51779aea231d9b3f2028f |
| `gates/f76/runs/dry/cases_f90.npz` | 6b72044d6da88af098d993ca20dc0cdee62cc6dfe616491e5be73ee62e192eee |
| `gates/f76/runs/dry/Rb.npy` | 5ba87c50c6d0e960474cfb0d67af027b21b6204886654375041f10c231135aa6 |
| `gates/g72/runs/main/maps.npz` | 0af27c81c446377b5923205adf0a9f36210f54af6b9c987455ee105f765653cd |
| `gates/g71/inputs/maps.npz` | 8979074660cf9a9a6bb5d966857c0c3f8780bd9f91f59b3c4aa894d8280f7644 |
| `gates/g71/runs/main/3d/operator/pact.A.npz` | 4c2f7a2218ee737c342b1e2c415964f8d48cc6db782512a878c7136b131f7ef8 |
| `configs/stacks/g71_3d.yaml` | 2ec9d132844bcb400620afe20913fd5aaa66d2d48f767fcfbe9d8ba79330ee45 |

- **Design checks:** built on G84's operator, parity checked before scoring; cal only before this, test scored
  once; imports by package; the noise floor uses the bar's statistic; the score summary is shared
  (`opentsense.bench.score.means`), G84's pilot constants stay in `gates/f76/build.py`.

_Wording edited on 9 Dec 2026, after the run, to drop internal process notes; bar, rules and pins unchanged (see
README)._
