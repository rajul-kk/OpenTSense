# F57 registration (written 30 Nov 2026, after the dry run, before the gated run)

### F57: Does G110's estimator ranking hold on IHP SG13G2 CPU maps? (RQ2; todo-gates F57) · REGISTERED

- **Why.** G110 fitted and ranked its estimators on ASAP7 power maps only. F46 built a sealed g71 case set whose CPU
  (buried, `bot`) die maps come from the same Ibex built on IHP SG13G2 (G75), which G110's estimators have never
  scored. Not a realism test: the node (130 nm vs 7 nm) and the PDK kind (foundry vs predictive) change together.
  Draft and dry run: `draft.md`.
- **Path.** `run.py`: G110's full estimator set (`FULL_ESTS`, 11) fitted on G109's g71 train split (240 cases,
  content sha256 = G110's pin) through G110's `_score_seen`; the same fits predict F46's `g71_ihp`
  (`gates/f46/cases/v1/g71_ihp.npz`, content sha256 faf64765..., 100 cases, kernels ihp_k0-k4, 20 each, test split
  only, tag `unseen-design-ihp`) through G110's unseen-design scorer `_score_cva6`, and G110's cva6 case set as an
  in-run parity check. `evaluate.py` scores `scores.json` and `per_case.npz` into `result.json`. Run:
  `python gates/f57/run.py gates/f57/runs/main` (medium slot, 2.5 GB, about 5 min, `OMP_NUM_THREADS=4` as G110), then
  `python gates/f57/evaluate.py gates/f57/runs/main`.
- **Pins.** `run.py` hashes F57's files, G110's runner and record, the three case sets and every loaded repo module
  at the start and the end; a missing file stops it before scoring, any change stops it without a record. The run
  directory is created exclusively before any fit (one attempt per directory, even a failed one). `--dry-check`
  scores cva6 in g71_ihp's place and neither reads nor hashes g71_ihp.
- **Scope and statistic.** Buried die `bot`; gated on the four active kernels ihp_k0-k3 (80 cases); per estimator the
  mean over kernels of the kernel median (G110's statistic; `mlp_3seed` as G110: the mean of the three seeds'
  kernel medians). Bars are on point values; G110's paired group bootstrap (10,000, seed 0) CIs and G110-style
  verdicts are reported, not gated (four kernels give a coarse bootstrap).
- **PASS if all hold:**
  - 1a: |ridge_map - field_model| peak error < 0.0311 K (3 x G110's rerun floor SD, its tie margin).
  - 1b: ridge_map - bayes_ref pow_rel <= -0.00167 (3 x G110's floor SD, G110's "holds" direction).
  - 2: |mlp_3seed - ridge_map| peak error < 0.1106 K (3 x G110's floor SD).
  - The three lowest peak errors among `average`, `field_model`, `bayes_power`, `bayes_lw`, `bayes_ref`,
    `ridge_map`, `ridge_map_a10000`, `mlp_3seed` are {field_model, ridge_map, mlp_3seed} (any order); a tie
    between third and fourth place fails this part.
  - field_model and ridge_map peak error each <= 0.30 K.
  - ridge_map pow_rel <= 0.65 and below `average`'s pow_rel.
- **Validity (INCONCLUSIVE, not FAIL).**
  - Case sets: g71 train and cva6 content sha256 equal G110's pins, g71_ihp equals F46's (faf64765...); fits use the
    240 g71 train cases only.
  - In-run parity: cva6 scored with the same fits equals G110's recorded cva6 extension (every summary number, all
    11 estimators, difference 0.0).
  - Schema: 100 cases, 20 per kernel ihp_k0-k4, test split only, tag `unseen-design-ihp`, dies [top, bot] with
    `bot` buried, noise 0.1 K, sensors equal to G109's g71.
  - Every per-case peak and RMSE finite for all 11 estimators; pow_rel and total_rel finite for every power
    estimator; the smallest true buried-die power norm over the active cases above the metric's 1e-30 clamp.
  - Sanity on the active kernels: ridge_map_a10000 - ridge_map peak >= 0.0573 K (3 x G110's floor) with CI above 0;
    field_model - average peak below 0 with CI below 0.
  - Not coincident: median |ridge_map - field_model| predicted buried peak over the active cases > 0.01 K.
  - Inputs unchanged start to end; `evaluate.py`, this registration and G110's runner equal the run's recorded
    hashes; every per-case array has its full shape (100 cases x 2 dies); predicted peaks and the power norm
    finite; a record that cannot be read is INCONCLUSIVE.
  - In-run parity covers exactly the 11 estimators plus `mlp_3seed`, with identical summary keys.
- **Reported, not gated.** All five kernels (contrasts, peaks, pow_rel); ihp_k4 (sleep kernel, 0.42x the active
  power) alone; G110-style verdicts; every estimator's summaries; the CIs.
- **Disclosed from the dry run.** The gated path on G110's cva6 reproduced G110's recorded cva6 extension exactly
  (`dry/parity.json`; fit 251 s). On cva6, three parts would fail: 1a +0.158 K, top-3 (bayes_power 0.275 K beats
  ridge_map 0.285 K) and 2 (-0.146 K). g71_ihp was not read by any dry run (`run.py --dry-check` substitutes cva6). The runner's dry check
  (`dry/runcheck/`, 240 s, cva6 parity 0.0) was then scored by `evaluate.py` with its target constants pointed at
  cva6: a valid record, and INCONCLUSIVE for each injected fault (empty or non-zero parity, a short array, changed
  end hashes, an infinite power norm, a NaN predicted peak, the dry flag, a changed evaluator hash, an unreadable
  record).
- **Prediction.** FAIL is likely if IHP behaves like cva6 (another unseen CPU pattern under the same fits): 1a and the
  top-3 are the tight parts. PASS if the IHP maps, tiled to G71's budget, stay close to the training distribution.
- **A fail means.** At least one registered part missed on the four active IHP SG13G2 kernels under F46's tiled,
  G71-budget scaling: G110's ASAP7-fitted buried-die ranking or accuracy does not transfer there, without separating
  node from PDK effects.
- **Not claimed.** Node and PDK effects are not separated; IHP maps tiled and scaled to G71's budget (absolute power
  is not IHP's); five kernels, TT; one stack (g71).
- **Who fixed the bars.** The student delegated the choice to two reviewers and the author's triage (29 Nov; 30 Nov:
  "ok do all these gates"). Two reviewers set bars independently from the same brief (`cleanup/f57_bar_brief.md` in
  the project notes); each part takes the stricter of the two:

  | Part | Reviewer 1 | Reviewer 2 | Registered |
  |---|---|---|---|
  | Scope | k0-k3 gated; all five and k4 reported | k0-k3 gated; all five and k4 reported | equal |
  | Statistic | point sign-and-size; CIs reported | point values; CIs reported | equal |
  | 1a | abs diff <= 0.10 K | abs diff < 0.0311 K | reviewer 2 |
  | 1b | <= -0.0017 | <= -0.00167 | equal |
  | 2 | reported | abs diff < 0.1106 K | reviewer 2 |
  | Top-3 by peak | {field_model, ridge_map, mlp_3seed} | reported | reviewer 1 |
  | Peak budget | field_model and ridge_map <= 0.30 K | ridge_map vs 0.30 K reported | reviewer 1 |
  | Power budget | ridge_map pow_rel <= 0.65 and < average | reported vs 0.571 | reviewer 1 |
  | Validity | content pin, schema, in-run cva6 parity, finiteness, active-slice controls, non-coincidence, no overwrite | content pin, schema, train-only fits, finiteness, clamp, active-slice controls | union |

Amendments go below, dated, each with the reason. Never re-run until it passes.
