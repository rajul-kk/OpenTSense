# F56 registration (written 30 Nov 2026, after the dry run, before the gated run)

### F56: Do G110's estimator verdicts hold when the benchmark maps include glitch power? (RQ2; todo-gates F56) · REGISTERED

- **Why.** Every benchmark power map is zero-delay, so it leaves out glitch power. G96 measured, for one window per
  design on G99's layouts, how much glitches add: Ibex x1.172 and TPU x1.236 in total, unevenly across tiles (TPU
  tiles x1.00 to x2.03; Ibex 4 x 4 regions x1.006 to x1.706). Draft and dry run: `draft.md`, `dry/glitch.py`,
  `dry/glitch.json`.
- **Change** (draft arm A). G96's factor (delay / zero per 32 x 32 tile; tiles under 0.1% of the window's power take
  the design's window total) applied where the benchmark's maps live, then v2-g71 and v2-s2 rebuilt through G84's
  unchanged `make_cases` with G109's arguments:
  - `total`: TPU tiles x their factor and the TPU budget x1.236 (g71 only; S2 has no TPU), CPU budget x1.172.
  - `regional` (**gated**): as `total`, plus each CPU region's toggles x its pooled factor (one window's pattern
    applied to every window).
  G96's TPU window is G100's W1 (maps correlate 1.000), so the tile factor applies tile for tile to W1-W3. G96's
  Ibex window ran the layout on which G109's CPU run groups its regions (identical location files); G81b's region
  is r = 4 iy + ix with iy from the die's lower edge, as G96's tile rows, so G96's tiles pool 8 x 8 into the regions
  in row-major order (checked per instance by the runner).
- **Path.** `run.py`: per stack, four builds (`front`: G84's path, must rebuild G109's sha256; `unit`: every factor
  1 through F56's path, every array equal to front; `total`; `regional`), then G110's full estimator set
  (`FULL_ESTS`, 11) fitted on each arm's train split (240 cases) and scored once on its test split (80 cases, 4
  program groups) for front, total and regional through G110's `_score_seen`. `evaluate.py` scores `scores.json`
  and `units/` into `result.json`. Run: `python gates/f56/run.py gates/f56/runs/main` (medium slot, 3 GB, about
  30 min; no `OMP_NUM_THREADS`: builds use the default thread count, as G109's, and scoring is limited to 4 BLAS
  threads inside `run.py`, as G110's `OMP_NUM_THREADS=4`), then `python gates/f56/evaluate.py gates/f56/runs/main`.
- **Pins.** `run.py` hashes F56's files, the dry builder, G84's builder and split, G110's runner and record, G96's
  maps and location file, G100's TPU maps and Ibex location file and every loaded repo module at the start and the
  end; every file G84's builds read (stack, operator, G71 maps and fields, S2's operator and references, G109's CPU
  run with every timeline) is pinned from the builds' own input inventory and re-hashed at the end. A missing file
  stops it before scoring, any change stops it without a record. `evaluate.py` checks its own hash, this
  registration's, G110's runner's and G110's record's (the peak budgets' reference) against the run's. The run directory is created exclusively first (one attempt per directory, even a failed one).
  `--dry-check` scores the cal split (runner check only).
- **Statistic.** Logic die (g71 `bot`, s2 `base`), test split; per estimator the mean over the 4 test groups of the
  group median (G110's; `mlp_3seed` the mean of the three seeds' group medians); contrasts by G110's paired group
  bootstrap (10,000 resamples, seed 0).
- **PASS if all hold, on the `regional` arm of both stacks:**
  - 1a ties: |ridge_map - field_model| peak error < 0.0311 K (g71), < 0.0623 K (s2) (3 x G110's floor SD, rounded
    down).
  - 1b holds: ridge_map - bayes_ref pow_rel <= -0.00167 (g71), <= -0.00145 (s2), and its CI upper end < 0.
  - Peak budget, relative: min(field_model, ridge_map) peak error <= 1.35 x G110's recorded value (g71 1.35 x
    0.132295 = 0.17860 K; s2 1.35 x 0.388306 = 0.52421 K).
  - Peak budget, absolute: the best peak error of the panel `average`, `field_model`, `bayes_power`, `bayes_lw`,
    `bayes_ref`, `ridge_map`, `mlp_3seed` (the over-regularised control excluded) <= G110's best of the same panel
    + 0.050 K on g71 (0.132295 + 0.050 = 0.18229 K) and + 0.150 K on s2 (0.381505 + 0.150 = 0.53151 K).
- **Validity (INCONCLUSIVE, not FAIL).** Common:
  - inputs unchanged start to end; `evaluate.py`, this registration and G110's runner equal the run's recorded
    hashes; not a dry check, test split;
  - G84's path rebuilds G109's v2-g71 and v2-s2 sha256s; the unit-factor build equals front in every array;
  - front scored through F56's runner reproduces G110's recorded test summaries (every number, every estimator
    including `mlp_3seed`, identical keys) within 1e-6 on both stacks;
  - the recorded factors equal those recomputed from G96's maps (TPU tile array with the low-power fallback, totals,
    Ibex 4 x 4); the two Ibex location files identical; per placed instance G96's tile pooled 8 x 8 equals G81b's
    region (0 mismatches); G96's TPU zero-delay map vs G100's W1 correlation >= 0.9999;
  - a record that cannot be read is INCONCLUSIVE.
  Per glitch arm and stack (the regional arm's checks gate; the total arm's set its reported validity):
  - plumbing check (G84's PACT comparison) < 0.01 K; G84's TPU budget constant restored after the build; every
    power bin >= 0; every array other than T, readings and P equal to front (case order, groups, splits, workloads,
    sensors);
  - CPU block power (logic-die total less G84's dark power, summed over cases) / front's = 1.172 within 1%; g71 TPU
    W1 block power (top die less 0.4 W dark) / front's = 1.236 within 1%;
  - 240 train cases, 80 scored, 4 test groups; every per-case peak and RMSE finite for all 11 estimators, pow_rel and
    total_rel for every power estimator; every contrast and CI endpoint finite;
  - sanity: ridge_map_a10000 - ridge_map peak >= 3 x G110's control floor SD (0.057276 K g71, 0.636554 K s2) with CI
    lower end > 0; field_model - average peak < 0 with CI upper end < 0.
- **Reported, not gated.** The `total` arm (same parts, its own validity); contrast 2 (mlp_3seed - ridge_map) and
  G110-style verdicts for 1a, 1b, 2 on each arm; every panel estimator's peak error on front, total and regional.
- **Disclosed from the dry run** (cal split only; `dry/glitch.json`). Parity and unit-factor builds exact on both
  stacks. Cal-split logic-die peak errors, zero-delay -> total -> regional: g71 field_model 0.139 -> 0.146 -> 0.163 K,
  ridge_map 0.152 -> 0.166 -> 0.183 K; s2 field_model 0.260 -> 0.323 -> 0.439 K, ridge_map 0.270 -> 0.348 -> 0.452 K.
  ridge - bayes_ref pow_rel on cal: g71 -0.0060 / -0.0145 / -0.0201; s2 +0.0002 / +0.0001 / -0.0006. Builder
  invariants on the dry builds: CPU block ratio 1.1720 on both stacks, g71 W1 block ratio 1.2362.
  The runner's dry check (`dry/runcheck/`, cal split, 1,621 s) ran every build and score. Results:
  - Orientation: 0 of 48,798 instances mismatched. Location files identical. W1 correlation 0.99999.
  - Unit arrays equal front. CPU block ratio 1.17203, W1 1.23617, plumbing 0.0050 K, every power bin >= 0.
  - Front missed G109's sha256 on both stacks, because the check ran with `OMP_NUM_THREADS=4`: G84's readings
    differed by 5e-14. Builds now keep the default thread count, which reproduced G109's sha256s in the dry
    script, and only scoring is limited to 4 threads.
  - On cal, s2 regional missed both sanity controls: ridge_map_a10000 - ridge_map +0.600 K, CI -0.164 to 1.223
    (bar >= 0.637 K, CI > 0); field_model - average -0.811 K, CI upper end +0.009. s2 front and total and every
    g71 arm passed them. The same on the test split would make the result INCONCLUSIVE.
  - Cal contrasts on regional: 1a g71 +0.020, s2 +0.013; 1b g71 -0.0201, s2 -0.0006.
  `evaluate.py` was checked on that record: as recorded it is INCONCLUSIVE (dry check, cal); with the dry flags
  set to a test record it scores; each injected fault gives INCONCLUSIVE.
- **Prediction.** FAIL likely on s2: the cal-split regional rise (field_model x1.69) exceeds the 1.35x budget, and
  s2's 1b was -0.0006 on cal (the bar is -0.00145). g71 likely holds 1a and 1b, and its peak budget is close
  (cal field_model x1.17).
- **A fail means.** With one measured window's glitch pattern applied to every window, at least one stack loses a
  required G110 contrast verdict or its logic-die peak error grows beyond the stated budget, so G110's zero-delay
  results must be qualified as glitch-sensitive there; `total` vs `regional` separates uniform power growth from
  the regional pattern.
- **Not claimed.** One window's per-tile pattern stands for every window; full-swing toggle counting as G96; TT
  only; no delay-aware Ibex timelines (draft arm B not run).
- **Who fixed the bars.** The student delegated the choice to two reviewers and the author's triage (29 Nov; 30 Nov:
  "ok do all these gates"). Two reviewers set bars independently from the same brief (`cleanup/f56_bar_brief.md` in
  the project notes); each part takes the stricter of the two:

  | Part | Reviewer 1 | Reviewer 2 | Registered |
  |---|---|---|---|
  | Gated arm | regional, both stacks; total reported | regional, both stacks; total and contrast 2 reported | equal |
  | 1a | ties, abs diff < 0.0311 / 0.0623 K | ties, abs diff < 0.031106 / 0.062335 K | reviewer 1 (rounded down) |
  | 1b | holds, <= -0.00167 / -0.00145, CI < 0 | holds, <= -0.001665 / -0.001449, CI upper < 0 | reviewer 1 |
  | Peak, relative | min(field_model, ridge_map) <= 1.35 x G110 | none | reviewer 1 (exact 1.35 x) |
  | Peak, absolute | none | panel best <= G110 best + 0.050 / 0.150 K | reviewer 2 |
  | Validity | front reproduces G110; provenance and orientation; P >= 0, plumbing, power ratios, budget restored; single pass, counts, per-case finiteness | parity, unit arrays, preserved arrays, factors incl. fallback, train-only fits, finite metrics and CIs, sanity controls | union |

Amendments go below, dated, each with the reason. Never re-run until it passes.
