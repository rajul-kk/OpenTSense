# F55 registration (written 30 Nov 2026, after the dry run, before the gated run)

### F55: Do G110's cva6 unseen-design results hold when cva6's cache macros carry modelled SRAM power? (RQ2; todo-gates F55) · REGISTERED

- **Why.** cva6's eight cache macros are ASAP7 `fakeram7` placeholders: G75 gives each 3.09 mW whatever the workload
  (28.7-32.9% of cva6's power), each at one point, so the peak tile of every G75 cva6 map is a macro tile. G109's
  cva6 case set and G110's cva6 results (section 4 of its README) inherit that shape. Draft and dry run: `draft.md`,
  `dry/counts.py`, `dry/cacti_sweep.py`, `dry/power.py`, `dry/maps.py`, records in `dry/out/`.
- **Change.** Each macro's line in G75's per-instance report is replaced by reads x E_read + writes x E_write over
  the window plus leakage (incl. gate leakage). Counts come from G75's own gate-level VCD windows (`vcd_ic/w0-w4`,
  each spanning 910,000 ps; 999 rising edges per macro clock; held ce/we values at each rising edge). Dynamic power
  divides the window's access energy by 999 x 910 ps = 909,090 ps, the span the 999 counted edges cover
  (`dry/power.py`). Energies and
  leakage come from CACTI 7 (commit 1ffd8df, image `opentsense:f55-cacti`, `docker/Dockerfile.f55`) at 22 nm as
  `"ram"`, 1 bank, from CACTI's shipped `cache.cfg` with only the named lines changed. The 22 -> 7 nm factor is not
  settled, so five arms carry it: itrs-hp x1, x0.5, x0.25 (energy and leakage scaled together), itrs-lstp x1,
  itrs-lop x1. Replacement and tiling are checked on all five windows k0-k4; only k0-k2 (G109's cva6 kernels) are
  rescaled and built. Each arm's 32 x 32 map is tiled as G109 tiles (`pmaps.tile_map`, `inst_loc.csv`) and rescaled to
  G75's tile total for its kernel, so only the map shape changes (G109 sets each case's CPU power from the map total
  over the kernel mean).
- **Path.** `run.py`:
  1. per window k0-k4, CACTI power per macro (`dry/power.window`) from the pinned counts and CACTI records;
  2. G109's shared g71 context (`amend_cases._g71_common`) and G75's cva6 maps (`load_cva6_maps`);
  3. per arm, the 8 macro lines replaced (`dry/maps.replace_macros`), tiled and rescaled, then built through G109's
     unchanged `build_cva6` (seed 1091, kernels k0-k2, 60 cases, all test, FF); the `g75` arm goes through G109's
     own maps and must reproduce G109's `cva6.npz`;
  The run is launched with `OMP_NUM_THREADS=4`, as G109's build (`g109/amend.md`) and G110's scoring
  (`g110/README.md`), and the g71 context and builds also run under `threadpool_limits(4)`: at other counts the
  solve sums in another order and the readings move by about 1e-14 K, enough to change the case-set sha256.
  4. if every pre-score check below holds: G110's full estimator set fitted once on G109's `g71.npz` train split
     (4 threads), the `g75` arm scored first, its summaries and per-case arrays compared with G110's cva6 unit, then
     each CACTI arm with the same fits. A failed pre-score check or G75 parity stops before any CACTI arm is scored
     and is recorded (`aborted`).
  `evaluate.py` turns `scores.json`, `build/` and `units/` into `result.json`. Run (repo root, medium slot, 2 GB;
  every dry check completed in a 2 GB slot, peak not measured; the gated run also scores five arms): `OMP_NUM_THREADS=4 python gates/f55/run.py gates/f55/runs/main`, then
  `OMP_NUM_THREADS=4 python gates/f55/evaluate.py gates/f55/runs/main`.
- **Pins.** `run.py` hashes F55's files, the dry scripts and records (counts, CACTI configs and outputs, stock cfg,
  the k0-k4 map table), the Dockerfile and `versions.env`, G109's builder and checks, G84's case builder, G110's runner
  and cva6 unit (`.json` and `.npz`), G109's
  `g71.npz` and `cva6.npz`, G75's result and power reports, `inst_loc.csv`, the five VCDs, the files G109's g71
  context reads, and every loaded repo module, at the start and the end; every file G109's builder hashes is
  re-hashed at the end. Any change stops it without a record. The run directory is created exclusively (one
  attempt per directory). `evaluate.py` checks its own hash, this registration's and `pins.json`'s against the run's.
  `pins.json` (written by `dry/make_pins.py` from the clean dry record `dry/runcheck-v9`) freezes the reviewed inputs
  (95 files and modules, run.py included), each arm's case-set sha256 (6, all distinct), the Python, NumPy, SciPy,
  scikit-learn and threadpoolctl versions, and the CACTI image id with its binary and 22 nm tech-file sha256. The
  CACTI image details were read on 30 Nov, after the sweep, from the image tag the sweep used: they describe the image
  now, not a record made at sweep time. What the arms use, the 12 CACTI configs and outputs, is pinned byte for
  byte, and all 12 configs regenerate from the stock cfg (reviewer 2's check). A gated run cannot start without a
  complete `pins.json` (`run.pins_complete`, shared by the runner and the evaluator: every section present, every
  dry-check input and all six builds hashed, the versions and every CACTI provenance field filled).
- **Statistic.** cva6 test cases (60, 3 groups k0-k2); per estimator, die and metric, the mean over the 3 groups of
  the group median (G110's; `mlp_3seed` the mean of the three seeds' group medians). Point estimates gate; no
  bootstrap CI (3 groups give only 10 distinct resamples).
- **PASS if all hold, on every one of the 5 CACTI arms:**
  - Buried peak: `bot` peak error field_model <= 0.2266 K, mlp_3seed <= 0.2394 K, ridge_map <= 0.50 K.
  - Buried ranking: max(field_model, mlp_3seed, ridge_map) `bot` peak error <= min(bayes_ref, ridge_map_a10000,
    average) - 0.50 K.
  - Top: mlp_3seed `top` peak error <= 1.50 K and min(field_model, ridge_map) - mlp_3seed >= 0.50 K.
  - Buried power: min `bot` pow_rel over ridge_map, bayes_ref, mlp_3seed, bayes_power, bayes_lw >=
    max(0.20, 0.70 x average's).
- **Validity (INCONCLUSIVE, not FAIL).**
  - inputs unchanged start to end and equal to `pins.json` at the start; the evaluator's own loaded files equal the
    run's recorded hashes; `evaluate.py`, this registration and a complete `pins.json` equal the run's; not a dry
    check; `OMP_NUM_THREADS=4` and the pinned library versions; G109's `g71.npz` content sha256 ad8dcd19...
    (G110's pin);
  - every arm's build sha256 as pinned, both as recorded and re-hashed by the evaluator from `build/`, with the group
    order as recorded; all six builds scored, each as built (checked by the evaluator; the runner's pre-score checks
    run before anything is scored); the six arms' score payloads all different in content;
  - the record's pre-checks equal the evaluator's recomputation exactly (same keys, values literally `true`);
  - counts: no X on any enable, 999 rising edges per macro in every window; CACTI: 12 runs, rc 0, finite positive
    energies and leakage, access time < 0.91 ns;
  - per arm and window k0-k4: exactly 8 lines changed, all 8 macros (each located), every other line untouched, the
    unlocated names equal G75's, tile sum vs located report sum within 1e-6 relative; the `g75` arm changes no line;
  - plumbing on both dies (top, bot) finite, >= 0 and within G109's limit (`check.PLUMB_K`, taken from the code);
  - the `g75` arm's map equals G109's within 1e-12 W; its build reproduces `cva6.npz` sha256 68fe6151...; its scores
    equal G110's cva6 unit (identical keys; every summary number within 1e-9, MLP estimators within 1e-6; every
    difference finite and >= 0), and its per-case arrays equal G110's `cva6.npz` (same keys and shapes; within the same
    tolerances), both as recorded by the runner and recomputed by the evaluator from the saved unit, whose estimator
    set and case-set metadata must equal G110's;
  - every build: 60 cases, all test and unseen-design, groups exactly cva6_k0-k2; every unit: `.npz` and `.json`
    digests as recorded, case-set sha256 as its build, 60 scored, dies top and bot, group order as its build;
  - every per-case metric (peak, RMSE, hotspot, pow_rel, total_rel) present, 60 x 2, finite and >= 0 for every
    estimator (the field model's power metrics exempt: it predicts no power map); aggregates in float64; on each
    CACTI arm, every aggregate value (each estimator's mean of group medians, per die and metric) and every number
    in each bar part (value, threshold, operands) finite, a non-finite one being INCONCLUSIVE, not a failed bar.
    Group medians, leave-one-out means, signed gaps and the `g75` arm's statistics are reported without a separate
    finiteness check (they derive from the finite per-case metrics above);
  - a record that cannot be read is INCONCLUSIVE.
- **Reported, not gated.** Per arm and die: every estimator's peak error and every power estimator's pow_rel
  (`ridge_map_a10000` and each MLP seed included), each pow_rel's signed gap to average's with reviewer 2's marker
  (|gap| <= 0.10 is "near baseline"), per-group medians and leave-one-kernel-out means; the k0-k4 map table
  (`dry/out/maps.json`); the G75 arm's scores; the thread pools after fitting (fits run as G110's, whose scores they
  reproduce exactly).
- **Disclosed from the dry run.** No cva6 case set was scored before this registration except the `g75` arm in the
  runner's dry check (parity only). Counts, CACTI and map tables: `draft.md`. Runner dry checks
  (`run.py <dir> --dry-check`; CACTI arms built, never scored):
  1. `dry/runcheck-v1` (30 Nov): stopped on `g75_rebuild_parity`. The rebuilt `g75` set equalled G109's `cva6.npz` in
     T, P, R, sensors and splits; readings differed by at most 3.6e-14 K because the build ran at OpenBLAS's default
     thread count. Fixed by building under 4 threads (Path above).
  2. `dry/runcheck-v2` (30 Nov, rc 0, 336 s, 2 GB slot): every pre-score check true; `g75` build sha256
     68fe6151...; `g75` scores equal G110's cva6 unit for all 11 estimators (max difference 0.0); inputs unchanged.
     Each CACTI arm built 60 test cases in groups cva6_k0-k2; peak rises (min-max over cases) were printed, not scored.
  3. Reviewer 2's re-check of record 2's runner: not ready (an arm could be swapped for the `g75` build and pass;
     reviewed inputs not frozen; malformed records could pass the pre-checks; the g71 context solve ran outside the
     thread limit). Fixed: `pins.json`, the stricter checks above, the g71 context under 4 threads.
  4. `dry/runcheck-v3` (30 Nov, rc 0, 316 s): as record 2, every arm's build sha256 identical to record 2's (the
     builds are deterministic); `pins.json` frozen from it.
  5. `dry/runcheck-v4` (30 Nov, rc 0, 328 s, `pins.json` enforced): every pre-score check true, `inputs_as_reviewed`
     and `builds_as_pinned` included; `g75` parity with G110 0.0.
  6. Reviewer 2's second re-check: not ready (the `g75` scores relabelled as every arm could pass; `g75` parity read
     the summary file, not the per-case arrays; a `null` pins file skipped the pin checks; scikit-learn's OpenMP pool
     opened at 12 threads where G110 launched at 4; a recorded `1` counted as `true`, negative errors and float32
     overflow could pass). Fixed as written in Path, Pins and Validity above; the first `pins.json` was withdrawn.
  7. `dry/runcheck-v5` (1 Dec, rc 0, 358 s, `OMP_NUM_THREADS=4`): every pre-score check true; every thread pool at 4
     after the fit; `g75` summaries and all 52 per-case arrays equal G110's (max difference 0.0); build sha256s
     identical to records 2-4; `pins.json` frozen from it.
  8. `dry/runcheck-v6` (1 Dec, rc 0, 766 s on a loaded machine, `pins.json` enforced): all 13 pre-score checks true,
     `inputs_as_reviewed`, `builds_as_pinned` and `versions_as_pinned` included; `g75` parity 0.0 on summaries and
     arrays.
  9. Reviewer 2's re-check 3 (1 Dec): not ready. `scored_all_six` sat among the pre-score checks, so a gated run
     (nothing scored yet) would always stop before scoring; no dry check could show it, since a dry check never runs
     in the gated state. Fixed: the check moved to the evaluator, the pins validator
     (`run.pins_complete`) is shared by runner and evaluator, and `eval_synth.py` test 0 now runs the pre-score
     checks on a gated record before scoring (`dry_check` false, nothing scored, pins loaded): all true; with it the 32 faults below still give
     INCONCLUSIVE. The pins
     from record 7 were withdrawn (run.py changed).
  10. `dry/runcheck-v7` (1 Dec, rc 0, 5456 s on a CPU-starved machine): every pre-score check true, inputs
     unchanged start to end, `g75` arrays and summaries equal G110's (0.0); build sha256s as in records 2-8;
     `pins.json` frozen from it.
  11. `dry/runcheck-v8` (1 Dec, rc 0, 345 s, `pins.json` from record 10 enforced): all 13 pre-score checks true,
     `inputs_as_reviewed`, `builds_as_pinned` and `versions_as_pinned` included; `g75` parity 0.0 on summaries and
     arrays.
  12. Reviewer 2's re-check 4 (1 Dec): not ready. 22 pinned text inputs (`dry/maps.py`, `dry/power.py`, the
     stock cfg, the CACTI outputs and `cacti.json`, the counts and `maps.json`) were CRLF on disk, while
     `.gitattributes` commits text as LF: a checkout of the committed files would fail `inputs_as_reviewed`. Also
     a pins file missing one of the loaded modules still passed, and the validator took any non-empty CACTI
     digest. Fixed: the 22 files converted to LF, each proven to parse to the same content (JSON equal, Python AST
     equal, cfg and out lines equal); `dry/make_pins.py` refuses a CRLF text input and writes `pins.json` as LF;
     `inputs_as_reviewed` now also needs the pinned file set to equal the run's start set less the three files
     only a gated run hashes (evaluator, this registration, `pins.json`); `pins_complete` needs 64-hex digests,
     a `gates/f55/dry/` source record and the sweep's image tag. The pins from record 10 were withdrawn.
  13. `dry/runcheck-v9` (1 Dec, rc 0, 377 s, after the LF conversion): every pre-score check true, inputs
     unchanged start to end, `g75` arrays and summaries equal G110's (0.0); all six build sha256s identical to
     records 2-11, so the conversion changed nothing the arms use; `pins.json` frozen from it (95 inputs, LF).
  14. `dry/runcheck` (1 Dec, rc 0, 349 s, `pins.json` from record 13 enforced): all 13 pre-score checks true,
     `inputs_as_reviewed` (same file set as the pins), `builds_as_pinned` and `versions_as_pinned` included; `g75`
     parity 0.0 on summaries and arrays.
  15. Reviewer 2's re-check 5 (1 Dec): the line-ending fix holds (all 95 pinned hashes match the working files and
     what Git commits; the 12 configs regenerate byte for byte; the gated start set is the 95 pins plus the three
     gated-only files; the reconstructed gated pre-score state passes all 13 checks). Not ready only on commit
     order: the queue held an older `docker/versions.env` and no `docker/Dockerfile.f55`. Fixed by queueing the
     image files and every pinned F55 file ahead of this registration, each queued blob checked against the
     pins. Accepted nit, not fixed (it would change the pinned `run.py`): `pins_complete` would also take a
     `from_record` that leaves `dry/` through `..`, and a `sha256:` prefix on the binary and tech-file digests;
     the committed `pins.json` has neither.
  `dry/eval_synth.py` on a synthetic full record (record 13's `g75` scores, scaled by 1 + i x 1e-9 per arm so each
  payload differs, relabelled as each arm's pinned build, `dry_check` false; no CACTI arm scored) gives PASS with
  every part equal to G110's cva6 numbers within 1e-6 (`g110/README.md` section 4: `bot` peak 0.1266 / 0.1394 /
  0.2849 K, `top` mlp_3seed 1.1224 K, average pow_rel 0.6669). Each of 33 validity faults alone gives INCONCLUSIVE,
  each flagged by the check it targets. The 33 include the `g75` scores copied byte for byte under an arm's name, an
  arm's build file replaced by the `g75` build, an input not as reviewed or not covered by the pins, a wrong thread count or library version,
  `g75` arrays altered under an unchanged summary, -inf in plumbing or parity, `1` for `true`, a negative error, an
  empty pre-check record and a truncated unit (BadZipFile). Each of 5 bar pushes (one past each kind of threshold) on
  one arm gives FAIL with that part not ok. So G110's own cva6 numbers clear every bar: F55 asks whether that
  survives CACTI power.
- **Prediction.** Mixed. The buried-die bars likely hold (the `bot` die is smooth under the CPU block); the `top`
  result is the most exposed, since the macro spikes that made the linear maps fail on `top` shrink 3-20x.
- **A fail means.** At least one of G110's cva6 unseen-design results depends on `fakeram7`'s flat 3.09 mW macro
  power and does not hold for CACTI-modelled SRAM power in at least one cell-type or scale arm; the thesis reports
  that result as fakeram-sensitive with the CACTI figures.
- **Not claimed.** CACTI's model at 22 nm with a swept scale, not ASAP7 SRAM silicon; fakeram footprints and pin
  points kept (no SRAM layout); FF corner as G75; cva6 only; G110's fits unchanged (no retraining).
- **Who fixed the bars.** The student delegated the choice to two reviewers and the author's triage (30 Nov: "ok do
  all these gates"). Two reviewers set bars independently from the same brief (`cleanup/f55_bar_brief.md` in the
  project notes); each part takes the stricter of the two:

  | Part | Reviewer 1 | Reviewer 2 | Registered |
  |---|---|---|---|
  | Arms | every bar on all 5 arms | the same | equal |
  | Statistic | mean of group medians, no CIs | the same, plus per-kernel and leave-one-out reported | equal; reviewer 2's reports kept |
  | Buried peak | field_model <= 0.25, mlp_3seed <= 0.30, ridge_map <= 0.50 K | field_model <= 0.2266, mlp_3seed <= 0.2394 K | per estimator the lower |
  | Buried ranking | strong max <= weak min (bayes_ref, ridge_map_a10000, average) - 0.50 K | each strong beats bayes_ref and average by >= 0.10 K | reviewer 1 (implies reviewer 2's) |
  | Top | mlp_3seed <= 2.00 K, margin >= 0.50 K | mlp_3seed <= 1.50 K, margin >= 0.50 K | reviewer 2 |
  | Buried power | min power estimator >= max(0.20, 0.70 x average) | reported only (gap to average) | reviewer 1, gated; reviewer 2's gap reported |
  | Validity | parity 1e-6 (deterministic 1e-9); 8 lines; hygiene; pins; finite | parity 1e-6 with identical keys; unlocated set as G75's; fits reused; rescale to G75 totals | union, tighter tolerance |

Amendments go below, dated, each with the reason. Never re-run until it passes.
