# F54 registration (written 30 Nov 2026, after the dry run, before the gated run)

### F54: Do G110's estimator verdicts hold when the CPU block is a floorplan of real-scale Ibex cores? (RQ2; todo-gates F54, F58 folded in) · REGISTERED

- **Why.** Every benchmark CPU die stretches one Ibex core's 4 x 4 regional activity over a 1 mm block, scaled to
  G71's budget (G109's block 0 to 1.61 W per case, regional shares x27 apart). A real die at this scale holds many
  cores at their own power. Draft and dry run: `draft.md`, `dry/parse.py`, `dry/floorplan.py`, `dry/out/floorplan.json`.
- **Change.** On G71's buried die `bot`, G109's stretched block is replaced by 13 x 13 Ibex cores at 76.726 um pitch
  (997 um, inside G109's 1 mm block) at their own TT OpenSTA power: dynamic x 900/1400 (the reports carry the 900 ps
  activity rate; the layout's clock is 1,400 ps), leakage as reported, no budget scaling. In case (program p, segment
  s) core k runs p's window floor(s W / 20) + o_k (mod W) with seeded offsets o_k; a seeded 25% of cores run idle
  windows (seed 54; `dry/floorplan.py` unchanged). Dark power and the TPU die are G109's. S2 is not tested (500 um
  cells: the block is 2 x 2 cells).
  - `instance` (**gated**): each window's per-instance power re-binned at real coordinates (F58).
  - `uniform` (reported): each core's power spread evenly over its square.
  - The MPMD `mixed` arm is dropped (both reviewers).
- **Path.** `run.py`:
  1. parses every G109 CPU window's per-instance power (`dry/parse.py`) into the run directory;
  2. rebuilds G109's v2-g71 through G84's unchanged `make_cases` (G109's arguments, default thread count) and keeps
     every case's full power maps from its solver calls;
  3. per arm, builds the case set by superposition on G109's pinned `g71.npz`: dP = floorplan block - G84's stretched
     block on `bot`, T' = T + solve(dP), readings' = readings + dT at G109's sensors (G109's noise kept),
     `bot` bins += bins of dP;
  4. checks it against a direct solve of every case's full new power maps;
  5. fits G110's full estimator set (`FULL_ESTS`) on the train split (240 cases) and scores the test split once
     (80 cases, 4 program groups) for both arms, and for G109's `g71.npz` itself (harness parity). Scoring is limited
     to 4 BLAS threads, as G110's.
  `evaluate.py` scores `scores.json` and `units/` into `result.json`. Run: `python gates/f54/run.py gates/f54/runs/main`
  (medium slot, 3 GB, about 30 min), then `python gates/f54/evaluate.py gates/f54/runs/main`.
- **Pins.** `run.py` hashes F54's files, the dry scripts, G84's builder, G110's runner and record, G109's `g71.npz`,
  G100's location file and every loaded repo module at the start and the end; every file G84's rebuild and the parse
  read (G109's CPU run with every window report) is pinned from their own inventories and re-hashed at the end. Any
  change stops it without a record. The run directory is created exclusively (one attempt per directory).
  `evaluate.py` checks its own hash, this registration's, G110's runner's and record's against the run's.
- **Statistic.** `bot`, test split; per estimator the mean over the 4 test groups of the group median (G110's;
  `mlp_3seed` the mean of the three seeds' group medians); contrasts by G110's paired group bootstrap (10,000
  resamples, seed 0).
- **PASS if all hold, on the `instance` arm:**
  - 1a ties: |ridge_map - field_model| peak error < 0.0311 K (3 x G110's floor SD, rounded down).
  - 1b non-inferior: ridge_map - bayes_ref pow_rel <= +0.00167.
  - Ranking: field_model - average, field_model - bayes_ref and ridge_map - bayes_ref peak error each < 0 with CI
    upper end < 0.
  - Peak budget: field_model <= 0.132 K and ridge_map <= 0.143 K (G110's g71 test record, rounded down).
- **Validity (INCONCLUSIVE, not FAIL).**
  - inputs unchanged start to end; `evaluate.py`, this registration, G110's runner and record equal the run's
    recorded hashes; test split;
  - G109's `g71.npz` content sha256 is ad8dcd19...; G84's rebuild reproduces it;
  - parse: 419 windows (19 programs x 20 and 39 idle; 20 programs with idle); every window's map / report total within 1e-5; dynamic and
    leakage bins >= 0;
  - G84's stretched block plus dark power equals the rebuild's `bot` power map within 1e-7 W per cell, and its bins
    G109's stored `bot` bins within 1e-7 W;
  - per arm: block power per case equals the sum of its 169 scheduled cores' (dynamic x 900/1400 + leakage) within
    1e-10 W; the two arms' block totals equal within 1e-10 W per case; every core inside the block; dP zero outside
    the block; every array other than T, readings and P, and the `top` power bins, equal to G109's;
  - per arm, every one of the 400 cases: max |T' - direct solve| <= 1e-4 K on both dies; the sensor-noise residual
    (readings - T at the sensors) equals G109's within 1e-5 K;
  - scoring G109's `g71.npz` through F54's runner reproduces G110's recorded g71 test summaries (every number, every
    estimator including `mlp_3seed`, identical keys) within 1e-6;
  - per scored arm: 240 train cases, 80 scored, 4 groups; every per-case peak and RMSE finite for all 11 estimators,
    pow_rel and total_rel for every power estimator; every contrast and CI endpoint finite; ridge_map and
    field_model predictions not identical (max |peak_hat difference| > 0);
  - sanity: ridge_map_a10000 - ridge_map peak >= 0.057276 K (3 x G110's control floor SD) with CI lower end > 0;
  - a record that cannot be read is INCONCLUSIVE.
- **Reported, not gated.** The `uniform` arm (same parts, its own validity) and `instance - uniform` per estimator;
  contrast 2 (mlp_3seed - ridge_map); G110-style verdicts for 1a, 1b, 2; 1b classified as retained (<= -0.00167, CI
  upper < 0), tie, reversal (>= +0.00167, CI lower > 0) or unclear; every estimator's peak error and its ratio to
  G110's.
- **Disclosed from the dry run** (cal split only; `dry/out/floorplan.json`). Parse: 419 windows, map / total 0.999998
  to 1.000001. Reconstruction of G109's bins 1.4e-8 W. Floorplan block 0.458 to 0.719 W per case; `bot` peak rise
  30.4 to 50.0 K (G109 25.7 to 60.7 K). Cal-split `bot` peak errors, G109 -> uniform -> instance: field_model 0.139
  -> 0.065 -> 0.063 K, ridge_map 0.152 -> 0.064 -> 0.063 K, bayes_ref 2.13 -> 1.45 -> 1.52 K, average 4.91 -> 5.01 ->
  5.01 K. 1a on cal: +0.013 / -0.001 / -0.0004; 1b: -0.0060 / -0.0009 / -0.0013.
  The runner's dry check (`dry/runcheck/`, cal split, 950 s, every build and score of the gated path). Results:
  - G109's `g71.npz` is ad8dcd19...; G84's rebuild reproduces it; solver calls 1, then 4 x 100 cases, then the basis.
  - Stretched block vs the rebuild's `bot` maps 0 W; bins vs G109's 1.4e-8 W. Parse: 419 windows, max |map / total -
    1| 2.0e-6.
  - Both arms: conservation <= 2.4e-15 W; arm totals equal; cores inside the block; dP zero outside; other arrays
    and `top` bins equal G109's; direct solve <= 7.0e-6 K; noise residual <= 1.9e-6 K.
  - Cal, `instance`: 1a -0.0004 [-0.0117, 0.0089]; 1b -0.0013 [-0.0023, -0.0003]; field_model - bayes_ref -1.461
    [-1.487, -1.441]; contrast 2 +0.0054; ridge control +3.56 [2.81, 4.01]; field_model 0.0634, ridge_map 0.0629,
    mlp_3seed 0.0683 K. `uniform`: 1b -0.0009 [-0.0028, +0.0002].
  `evaluate.py` was checked on that record: as recorded it is INCONCLUSIVE (dry check, cal); with the dry flags set to
  a test record it scores; each of 18 injected faults gives INCONCLUSIVE (a uniform-arm fault: uniform invalid, the
  verdict kept).
- **Prediction.** PASS: the floorplan field is flatter, so field_model and ridge_map fall to about 0.06 K and tie,
  both stay far ahead of bayes_ref, and 1b sits near 0 (inside the non-inferiority margin).
- **A fail means.** G110's buried-die accuracy or ranking depends on stretching one scaled Ibex core over a 1 mm block
  and does not carry over to a floorplan of real-scale Ibex cores at their own TT power.
- **Not claimed.** No SRAM, uncore or interconnect power (F55); one core design; TT; window offsets and the idle share
  are a stated model, not a measured multi-core schedule; the TPU die keeps its stretched scale; G71 only.
- **Who fixed the bars.** The student delegated the choice to two reviewers and the author's triage (29 Nov; 30 Nov:
  "ok do all these gates"). Two reviewers set bars independently from the same brief (`cleanup/f54_bar_brief.md` in
  the project notes); each part takes the stricter of the two:

  | Part | Reviewer 1 | Reviewer 2 | Registered |
  |---|---|---|---|
  | Gated arm | instance; uniform reported; mixed dropped | the same | equal |
  | 1a | abs diff < 0.0311 K | abs diff < 0.031106 K | reviewer 1 (rounded down) |
  | 1b | diff <= +0.00167 (non-inferiority) | reported only (retained / tie / reversal) | reviewer 1; reviewer 2's classes reported |
  | Ranking | field_model, ridge_map - bayes_ref CI < 0 (field - average in validity) | field_model - average, field_model - bayes_ref, ridge_map - bayes_ref CI < 0 | reviewer 2 (union, gated) |
  | Peak | field_model <= 0.132, ridge_map <= 0.143 K | min(field_model, ridge_map) <= 0.132 K | reviewer 1 (implies reviewer 2's) |
  | Validity | reconstruction 1e-6 W; maps 1e-5; direct solve 1e-4 K on >= 5 cases; noise 1e-4 K; conservation 1e-9 W; scaffold; harness parity; non-identical | reconstruction 1e-7 W; maps 1e-5; direct solve 1e-4 K on 8 cal cases per arm; noise 1e-5 K; conservation 1e-10 W; split; control | union, tighter tolerance; direct solve on all 400 cases |

Amendments go below, dated, each with the reason. Never re-run until it passes.
