# G79 · Does an identified Kalman filter improve transient power estimates? (RQ2)

Draft for owner review. Solver selection, dry-run results and a numerical bar are pending. The task is due before the 15 January 2027 protocol freeze (`fyp/todo-gates.md:72`, `fyp/goals.md` §§6 and 20, `fyp/tasks.json` `g79-kalman`, `fyp/protocol.md`).

## Why this gate

G44 generated 3D-ICE sensor and region traces at **0.5 ms** and used a per-sample Bayesian steady inverse alongside a dynamic model. Its reduced plant came from ERA on step responses, with a modal fit as a fallback. `plant62.py` extends that construction with per-die mean input directions. G62 loads `Ae`, `Be`, `Ce`, the power basis `D` and sensor indices from `plant62.npz`. G68 generated its observations with that same discrete plant and estimated the unknown power coefficients with an augmented Kalman filter and a mean-reverting input process. Its quasi-static arm applied the steady Bayesian inverse to each reading. The plant was identified in origin and matched by construction in G68's test. G68 reported projected and unprojected power errors. Sources: `experiments/scratch_archive_2026-10-29/sens/{g44,plant62,g62,g68}.py`.

G81c's validity run reproduced the G69 guard-margin chain after `plant62.npz` was restored byte-identically from `experiments/scratch_archive_2026-10-29/sens/`. This establishes replay of that exploratory chain. G44 and G68 remain feasibility work until re-run in the clean FYP testbed. Use their design as a starting point and build new traces and a new fit for this gate. Sources: `gates/g81c/README.md` and `registration.md`, `fyp/failures.md` G81c entry, `fyp/plan.md` §2.3.

## One gated comparison

On the G93a `3d` stack, compare a causal **identified-plant augmented Kalman filter** against a **G44-style quasi-static Bayesian power estimator**. Both infer buried-die power each slot from the same sparse temperature readings and the same activity pseudo-measurement. The quasi-static estimator conditions the train-fitted power prior on the current slot using a train-derived steady sensor response. The Kalman arm uses a stable reduced dynamic model and carries the estimated thermal and power state between slots. Both use the same train-derived power basis, initialization information, sensor geometry, and score mask. Calibrate any method-specific hyperparameters on the same calibration groups. Score the unprojected truth in the common power bins so that basis truncation cannot erase an absolute error.

For each trajectory and paired sensor-noise draw, use the RMS error of the buried-die bin powers across the scored slots and bins (W per bin). Form the paired improvement as quasi-static RMSE minus Kalman RMSE. Average paired differences within each program, then average the program means with equal weight. Report the individual program differences and the group-level uncertainty. Fix the minimum improvement and decision rule only after the dry run. A valid miss means the identified filter has not demonstrated the required gain on this stack, cadence, sensor model and held-out programs.

**Reported controls.** Report the matched exact-plant versus identified-plant gap using the same readings, prior, basis, noise and scoring. Use the known thermal step operator in the exact arm and the train-trace fit in the identified arm. Plan the matched pair on PACT even if the owner chooses 3D-ICE or HotSpot for gated truth. Fit the identified control from its own PACT train traces and compare both control arms on the same held-out PACT traces. Size this reported control during the dry run. If full-size filtering is too expensive, use a separately pinned smaller PACT mesh with the same train/test separation and report the gap for that mesh. The known operator is exact for the discrete thermal dynamics on the shared input basis. Quantify any operator reduction separately. Defer Gillijns–De Moor and constrained moving-horizon estimation to a later gate, where unknown-input rank and horizon/constraint choices can be checked before comparing them.

## Truth solver and cost · owner decision

G94 passed for the step end, rise time and per-die peak trajectories on its registered cases. The unit JSONs retain per-die **peak and mean rise** series, with the last-row fields saved as separate NPZs. Earlier site temperatures require a new solve. `gates/g94/solve.py::rise` obtains the full per-die rise at each refined row end, and `on_grid` subsamples at the coarser row ends. The three public runners in `opentsense/thermal/run.py` return `{die: (n_slots, ny, nx)}` in K in transient mode. None has a public site-only return. For the dry run, gather the fixed sensor cells from these fields. For the main run, persist those sites, timestamps and required diagnostics, and stream or reduce full-field rows once the reduction is checked against a small full-field replay. A new direct probe output for 3D-ICE would need its own equivalence check. Sources: `gates/g94/{README.md,registration.md,run.py,solve.py}`, `opentsense/thermal/run.py`, archived `g44.py::tr_run`.

| Option | Early-time evidence | Full-size workload cost | Known matrices exposed here |
|---|---|---|---|
| **3D-ICE 4.0** | 1.446 K at 1 ms versus the 1-D reference's 1.439 K | G94 231 s. About 290 s for the illustrative G79 unit | No system-matrix export in the current OpenTSense runner |
| **PACT network with OpenTSense backward Euler** | 1.192 K at 1 ms with a 0.1 ms step, rising to 1.224 K at a 0.001 ms step | G94 321 s including matrix capture. About 400 s for the illustrative unit | Yes. Steady `run_pact(capture=True, return_src=True)` exposes sparse conductance `A`, RHS and source layers. `to_pact.capacity` and `to_pact.rhs` give the capacities and forcing used by `pact_transient` |
| **HotSpot 7, pinned G94 path** | 1.195 K at 1 ms in the `g94a` check (1.190 K in the earlier log) | G94 3,553 s. About 4,440 s for the illustrative unit | No system-matrix export in the current OpenTSense runner |

Early-time values are **source-layer means on the 1-D check stack**, from `gates/g94/dry/one_d.txt` and `one_d-g94a.txt`. G94's separate full-stack peak discrepancy involving PACT reached 0.398 K in the first 5 ms and 0.376 K thereafter (`gates/g94/record/result.json`, `first_5ms`, `c`). Carry those peak discrepancies alongside any PACT result. G94 provides no sensor-site agreement bound. Report one matched calibration trajectory with 3D-ICE and PACT site traces if the dry budget permits, with per-site RMS and maximum difference in the first 5 ms and later. Keep this comparison outside the verdict and state explicitly if it was unavailable.

The G94 timings in the table are the measured level-5 `3d programs` units (`gates/g94/record/result.json`, `level_solve_s`). G94's 24 level-5 units took **36,843 s** in total. This timing excludes the finer solve and the step case's separate steady check (`gates/g94/README.md`, `run.py::unit`). For planning, the G94 programs unit used 19 programs × 4 slots × 5 ms = 0.380 s of simulated time and 2,432 rows at level 5 (`settings.json`, `cases.py`, `registration.md`). The illustrative same-duration G79 unit has 760 sensor samples at 0.5 ms and 3,040 solver rows at a 0.125 ms substep. The estimates multiply the G94 times by 3,040/2,432, assume the same stack and conditions, and ignore fixed overheads. They are budget estimates. Measure one realistic full-grid unit, then the finer run and the identification and filter stages, before approving a batch. Include capture/setup, parsing, peak RAM, scratch and retained output bytes, with actual unit counts by split and solver. Reuse thermal truth across sensor-noise draws.

For the PACT control, use temperature rise from ambient, with `M = A + diag(C/h)`. One substep applies `M⁻¹(diag(C/h) x + B u)` via sparse solves, where `B` maps the input basis to the captured source layout. Compose the substeps and sensor lag into the sample-period operator. Check the capture's node count, RHS/source ordering, and a known-pulse replay against `pact_transient`. This is the known operator for **our discrete PACT path**. Budget the matched arm on a bounded scope without materializing a dense full-grid state matrix or assuming a full-grid covariance fits. Benchmark and name any covariance approximation before calling the control an exact-plant comparison. Sources: `opentsense/thermal/run.py::{run_pact,pact_transient}`, `opentsense/thermal/pact_capture.py`, `opentsense/stack/to_pact.py`.

3D-ICE is the proposed primary truth option on current early-time and cost evidence. PACT is the option if the owner prioritizes the same-solver known-operator control, with the measured discrepancies stated above. HotSpot is an eligible G94 path if its dry timing and site output justify the expense. Record the owner selection and pinned build before producing gated truth.

## Workloads, identification and observation

- **Splits and layout.** Reuse G84's recorded program assignments, `3d` geometry, power-bin mapping and sensor IDs. Read the assignments from `gates/g84/dry/cases.json` (`programs_by_split`) and match its fingerprint to `gates/g84/record/result.json::case_set.sha256`. Build causal timelines from ordered G81b 1,000-cycle windows (`gates/g81b/windows.py`). Declare the cycle-to-simulated-time mapping and top-die workload policy. Preserve order and integrate power over the same window boundaries used for counters. Identify, choose the basis and estimate all population priors on train program traces. Tune on cal programs only. Keep the test programs sealed until the recipe and bar are fixed. Dry work uses train/cal programs. Candidate held-out sensor seeds **41–50** are disjoint from **1–5, 21–30 and 31–40**. Record independent child streams for temperature and any proxy observation noise. Pair the draws across estimator arms. Repeated draws on one program stay in that program's group. Sources: `gates/g84/{make_cases.py,registration.md,record/result.json}`, `gates/g81b/{README.md,windows.py,record/result.json}`, `fyp/protocol.md` §§2–4.
- **Identification.** Build a train-only excitation set spanning the retained input directions. Check excitation rank and out-of-trace prediction error. Fit an ERA-style stable reduced plant to train response traces with explicit input offsets and prehistory. Use the calibration traces for order and noise/process-model selection and record rank and stability. Augment the thermal state with the current power coefficients: advance the coefficients by a train-fitted mean-reverting process, advance the thermal state with those coefficients for that interval, and update both states using the interval-end temperature and activity observations. Solve the gated test independently with the chosen thermal runner and full workload maps. Its controls never initialize from true hidden power or temperature. Give all arms the same declared ambient start and prehistory information. The exact control is the sole arm that can use the captured state operator.
- **Activity pseudo-measurement.** Superseded on 20 Nov by the decisions at the end of this draft (an on-chip power-proxy meter, with rail telemetry as the fallback); the counter design below is kept for the record. Proposed source was retired-instruction counts per cycle window from a separately logged Ibex architectural counter stream for the same executions. Record the counter signal or instrumented interface and the clock/window metadata. This stream is a new input to validate. The current G81b harness records cycle markers and regional gate toggles, and G84 already uses those toggles to construct its power targets. Keep the pseudo-channel independent of that construction. Fit a single train-only counter-to-buried-total-W calibration. Model its output as a noisy observation of the total of the current buried-die bins, with a train bias correction and a Gaussian observation error whose variance is estimated after aggregation to the declared sample period. Check temporal correlation, variance, coverage and dependence on temperature innovations on cal; freeze the noise model before test. Both arms see the same current completed-window counter observation. The scorer alone sees test power truth. Missing independent counter provenance or a degenerate calibration blocks this recipe before registration (`gates/g81b/tb/{ibex_tb_g81b.v,main.cpp}`, `gates/g84/make_cases.py`).
- **Sensor response.** Freeze the fixed site IDs/grid coordinates, initial sensor state, first-order lag constant, sampling cadence and additive temperature-noise model after the dry check. Use the lagged site signal before sampling and adding noise. Start at ambient. At each solver substep use a declared interpolation or hold rule for site temperature and a consistent exponential lag update, then take one sample at each filter slot end. Use the same lagged observations in both arms and fit the dynamic observation model with the lag included once. G84's noise setting is a starting reference and goal §20 motivates explicitly modeling lag.

## Time conventions · check before registration

- Use 0.5 ms as the initial sample-period candidate (archived `g44.py::DT`). Subdivide each filter interval into equal, representable solver rows. The 0.125 ms substep in the cost estimate is a pilot setting. Confirm the chosen step and a finer step on the actual converter and pinned solver, including 3D-ICE's parser and row-count guards (`opentsense/stack/to_3dice.py::steps_per_slot`, `gates/g94/solve.py`).
- With `k` zero-based and slot length `Δ`, input `P[k]` acts on `[kΔ,(k+1)Δ)`. The state at `kΔ` advances using that input. Observation `y[k]` is the reading at `(k+1)Δ`, tagged to the power of the interval just completed. With `m` solver rows per slot, that sample ends at zero-based row `m(k+1)−1`. Row 0 is the end of the first row. Thermal and sensor initial states at `t=0` are separate. Publish explicit time and source-window indices, and score a slot only with information available by its observation time. Match `gates/g94/solve.py::on_grid`.
- Stock PACT's Xyce PWL has a one-slot input delay. The PACT path under consideration is `run.pact_transient`, whose backward Euler uses row `k` without that delay. HotSpot must use the patched G94 build and the converter's `init_temp = stack.ambient_K`. HotSpot advances once per trace row, so refine by subdividing the trace (`gates/g94/draft.md` solver survey, `opentsense/stack/to_hotspot.py`, `opentsense/thermal/run.py`).
- Exercise a zero segment, a tagged pulse and its falling edge, and a known asymmetric sensor location. Compare the first and offset samples with an analytic small case and check expected row count, sample times, coordinate orientation and power integrals. Check that incorrect initial-temperature, one-row-shift and beginning-of-slot interpretations fail the pulse comparison. Fix any alignment error before scoring or freezing the protocol.

## Dry work, validity and records

1. Package the ID and causal filters under `opentsense/estimate/`, with shared trace/time, validation, scoring and paired aggregation in package code. Keep gate scripts as thin CLIs. Test a small independently solved linear thermal case with a known input, lag response and Kalman update. Check the recovered plant's input/output response and a known limiting steady response. Use this control every time, including after resume.
2. Before the bar is proposed, run the train/cal dry noise-floor exercise using paired noise repeats, the same input with a finer thermal step, and the fixed fit or a documented train-only refit according to which variation is being measured. Record group-level spread and sample counts, site/time checks, filter diagnostics, and actual full-size cost. Follow `fyp/plan.md`'s noise-floor rule when the owner fixes a minimum gain and its test. Record separate prediction error, fit rank and basis projection error so an apparently narrow score spread does not conceal a failed fit. Keep G84 test groups and final seeds out of the dry run.
3. Make a unit a fixed `(stack, program, trace, solver, resolution)` truth run, with per-estimator scoring checkpoints as separate units keyed to that truth and a frozen fit. Publish each finished unit to its local record atomically under its input hashes and positive end marker. Keep failed and interrupted attempts identifiable. On resume, verify the manifest and the existing unit's shapes, hashes and marker before skipping. Redo downstream scores if truth or the fit is redone. Save the planned unit list and an end marker for the complete run. The evaluator independently checks both, including finite common rows, group and seed disjointness, exact observation alignment, counter provenance, expected paired arms, and calibrated fit validity. Missing required units, failed controls or incompatible provenance yield **INCONCLUSIVE**. A valid comparison that misses the future bar yields **FAIL**.

**Reported only.** Exact-versus-identified gap on the documented control scope, site agreement if measured, absolute arm and per-program errors, early/transition versus settled diagnostics, projected-truth sensitivity, timing and resource costs. This gate concerns one simulated stack and a fixed sensor layout. Its inference does not extend to measured chips, arbitrary programs or sensor sites, stock Xyce/PACT or stock HotSpot, or governor safety.

**Activity channel options (owner, review 20 Nov).** The counter stream above is new simulation work on the G81b
harness and the riskiest item before the freeze. Fallbacks, in order of realism: (b) per-die rail power telemetry,
a noisy observation of each die's total power with a declared error (G67's 2% as the starting reference; it observes
the truth's total plus noise, so it says nothing about the split within the die); (c) no activity channel (temperature
readings only, both arms). Either fallback keeps the comparison paired; the choice is fixed before the dry run.

**Owner decisions before registration.** Pick the truth solver, the activity channel (counter, rail telemetry or none), and the budget for the known-operator and site controls. Confirm the sample period, lag, trace scope and independent counter source after the plumbing dry run. Fix the minimum useful improvement and its decision rule after reviewing the dry noise floor. Keep registration and test execution separate from this draft.

**Decisions (20 Nov 2026, made by the agent for the student at the student's request; `fyp/goals.md` decision 15).**
- **Truth solver:** 3D-ICE 4.0, as proposed above. The PACT known-operator control and the 3D-ICE/PACT site comparison run on a bounded scope (one cal program, three noise seeds, at most 2 h of heavy compute), reported only.
- **Activity channel: per-die rail telemetry at 2%.** Each die's total power for the completed slot, observed with Gaussian error of standard deviation 2% of that total (G67's figure, a synthetic setting, not a measured rail sensor). The error is drawn from its own child stream (L56) and paired across arms. It says nothing about the split of power within a die. The estimators are told a fixed error, 2% of the train
  mean die total, never one computed from the true total (G79-D1). The power basis keeps each die-total
  direction exactly (`PowerPrior.fit(..., keep=rail rows)`), so the rail observes what the basis represents (G79-D2).
  - The first choice was an on-chip power-proxy meter in the style of APOLLO (Xie et al., MICRO 2021) on longer RTL-simulated workloads. It depended on a smoke check, which failed on 20 Nov: the pinned RTL Ibex matched the gate-level CRC32 and EDN runs exactly, but the idle program trapped on an illegal instruction and returned a different checksum (`smoke/README.md`, `smoke/idle/check.json`).
  - The meter is not used unless a diagnosis of that trap passes a new smoke check before the dry run.
- **Thermal truth** is the draft's causal sequence of ordered G81b windows with the declared cycle-to-time mapping, solved by 3D-ICE.
- **Arms.** Gated: identified-plant Kalman against the quasi-static Bayesian estimator, with the same channel and sensors. Reported only: temperature-only, and a BPI-style baseline (Reda and Belouchrani, DATE 2017; Reda, Dev and Belouchrani, IEEE Sensors J. 2018) with one observed temperature per modelled unit and total power from a synthetic 2% rail model. It is never scored as if it used the sparse bins. Its NMF starts from steady-state temperatures, BPISS style (Said et al., IGSC 2018). The DBSCAN start of Elshamy et al. (arXiv 2410.21261) is not added: their 0.9–3.5% errors come from noise-free HotSpot runs on 2D floorplans with one sensor per unit, a setting this gate does not have.
- **Calibrated per arm on cal groups only:** the Kalman arm's mean-reversion time τ, and the quasi-static arm's
  temperature error inflated for steady-model error (G44's `qs(Y, infl)`). With raw sensor noise the quasi-static
  inverse trusts transient-biased readings over the rail and gets worse when the rail is added
  (`tests/test_estimate_dynamic.py`), so an uncalibrated quasi-static arm would be a straw man. Estimators:
  `opentsense/estimate/dynamic.py` (ERA, augmented Kalman with Joseph update, quasi-static inverse).
- **Time conventions:** 0.5 ms sample period, 0.125 ms substep with a 0.0625 ms check, first-order sensor lag of 1 ms, all frozen after the plumbing dry check.
- **Workload timelines (21 Nov 2026, agent for the student; dry step 1b).**
  - Clock: 900 ps, as in `gates/g81b/tb/ibex_tb_g81b.v`. A 1,000-cycle window is then 0.9 µs.
  - Problem: one pass of a program lasts 0.33-4.48 ms, against G94's 43 ms slow mode on `3d`. A program repeated
    without a break would be nearly flat per 0.5 ms slot. The comparison would then test only the warm-up from
    ambient, and could fail or pass for a reason unrelated to tracking.
  - So each program's timeline is **duty-cycled**: active phases (the program repeated in order) alternate with sleep
    phases at the power of G81b's recorded idle sleep windows (a train program, so no held-out information).
    Phase lengths come from a seeded child stream, spanning about 2-50 ms, so power changes on the stack's thermal
    time scale. The total is at least 200 ms. The phase seeds are recorded, and a program's phases stay in its group.
  - Top die: fixed at G84's W1 nominal (6.936 W active plus 0.4 W dark), so the comparison isolates the buried CPU.
  - The final partial slot is dropped, and G81b's partial-window footer is not used.
  - The power scale is normalised to the train-only median (7.3239558 mW). G84 used the suite-wide 7.2934106 mW;
    both values are recorded and disclosed.
  - Dense truth limit: only G81b's sparse OpenSTA windows carry direct power. Per-window power in between is G84's
    per-program mean scaled by the toggle ratios and region shares, a modelled truth; this is reported as a limit.
- **Solve cost (21 Nov 2026, dry step 1c; `dry/cost.py`, record `dry/record/cost-v1.json`).**
  - Unit: one cal program (`depthconv`, 405 slots, 202.5 ms) on the G84 `3d` stack (60 × 60 cells, two dies).
    3D-ICE ran in the pinned G94 image, capped at 6 GiB, at transient steps of 0.125 ms (1,620 rows) and
    0.0625 ms (3,240 rows).
  - Cost:

    | Step | Solve | Total | Per slot | Solver RSS | Scratch peak |
    |---|---:|---:|---:|---:|---:|
    | 0.125 ms | 157 s | 168 s | 0.41 s | 1.15 GB | 304 MB |
    | 0.0625 ms | 297 s | 319 s | 0.79 s | 1.31 GB | 608 MB |

    The whole run took 488 s. The container's cgroup peak was 1.57 GB, including the file cache. Retained site
    files are 233 kB.
  - A15: at both steps, the streamed site reader equals the full-field readback exactly, on all 16 sites and every
    row.
  - Step check (raw site temperatures at common row ends, 0.125 ms against 0.0625 ms):
    - after 5 ms, RMS 0.004-0.015 K and max 0.072 K over sites, below the 0.1 K sensor noise;
    - in the first 5 ms, one site reaches 0.25 K RMS and 0.56 K max (site index 4), and another 0.12 K RMS.
  - Budget at 0.125 ms, scaling linearly per slot:
    - train and cal, 16 traces and 6,860 slots: about 47 min;
    - the four test programs: a similar order, until their slot counts are known.
    At 0.0625 ms both figures double. One thermal truth serves every noise draw.
  - Proposal for the floor step:
    - solve truth at 0.125 ms, which is a light job (peak below 2 GB);
    - score only after the first 5 ms, as G94 did;
    - report the first-5 ms step difference as a limit.
- **Noise floor, first attempt (21 Nov 2026, dry step 2; `dry/truth.py`, `dry/floor.py`, records
  `dry/record/truth-v1.json` and `dry/record/floor-v1.json`).**
  - Truth: the 16 train and cal traces at 0.125 ms took 2,898 s, with a peak of 1.44 GB. depthconv reproduces the
    cost probe exactly (maximum difference 0.0 K).
  - Result on the four cal programs, ten paired noise repeats each, with leave-one-program-out recipes:
    - the Kalman arm's buried-bin power RMSE is **33.7% worse** than the quasi-static arm's, with a program-bootstrap
      lower bound of −35.9% and an absolute change of −0.0106 W per bin;
    - program means range from −31.4 to −37.4%;
    - noise-only sweep SD 0.10 pp, between-program SD 2.6 pp;
    - step sensitivity on depthconv: 0.02 pp between 0.125 and 0.0625 ms truth.
  - Near-miss controls (tau halved, tau doubled) score −47.6% and −45.9%. Zero-buried scores +17.3% against the
    quasi-static arm, so the quasi-static arm is itself worse than predicting zero for the buried die.
  - The identification is inadequate, so this is not yet evidence about tracking:
    - train FIR RMSE 0.42 K, four times the 0.1 K sensor noise;
    - 77% of the FIR norm lies in its last 10 of 192 slots, so the 96 ms response has not decayed;
    - every selected setting sits on a grid edge: order 16, tau 2 ms, quasi-static sigma 3 K.
  - Cause: every trace starts at ambient. The sites are still rising at the end (mean rise 25 K at 100 ms, up to
    55 K at 202 ms), so a slow stack mode far longer than the FIR horizon dominates every trace. The draft named
    this trap (the warm-up from ambient), and the duty cycle alone did not remove it.
  - Next (dry, no bar yet):
    - start each trace from a declared warm prehistory, the steady state at the train-mean power, so the traces
      test tracking about an operating point;
    - identify with that offset and prehistory stated, as the identification rule already requires;
    - widen the grids that hit an edge;
    - rerun the matched exact-operator control (PACT) to separate plant error from estimator error.
  - The L76 check stays open, and no bar is proposed.
- **Warm prehistory pilot (21 Nov 2026; `dry/prehistory.md`, `dry/preamble_pilot.py`, record
  `dry/record/preamble-v1.json`).**
  - Setup: depthconv at 0.125 ms, preceded by a constant train-mean preamble of 310 ms or 400 ms, plus an
    independent 3D-ICE steady solve at the same mean.
  - Handoff: the 310 ms preamble ends within 0.017 K of steady on every site; the 400 ms one within 0.003 K.
  - Insensitivity: the workload rows of the two runs differ by at most 0.015 K. Both pass the strict 0.05 K limit.
  - Cost:
    - 310 ms run: 399 s;
    - 400 ms run: 471 s;
    - steady solve: 18 s;
    - container peak 1.6 GB, scratch 0.90 GB.
  - Decided: **a 310 ms preamble** for truth-v2. It adds about 254 s per program, about 68 min for the 16 traces.
  - Identification then runs on increments about the warm state, in the rank-5 excited subspace (the top die is
    constant), with the L87 checks before any comparison.
- **Noise floor, second attempt (22 Nov 2026; `dry/truth.py`, `dry/floor.py --preamble-ms 310`, records
  `dry/record/truth-v2.json` and `dry/record/floor-v2.json`).**
  - Train FIR RMSE fell from 0.42 K (`floor-v1.json`, `fit`) to 0.025 K (`floor-v2.json`, `adequacy`). v2 changed
    both the start (warm preamble) and the inputs (increments in the rank-5 subspace), so the drop is not
    attributed to the preamble alone.
  - L87 still fails, so the comparison is not interpretable and its scores are not read: FIR tail 26% at 192 slots
    (limit 10%); ERA order 24 train RMSE 0.187 K (limit 0.1 K); leave-one-train-program-out 0.11-0.39 K, with the
    `crc32` and `ud` refits unstable (spectral radius 1.0114 and 1.0005); ERA gain change 105% from 192 to 384 slots;
    quasi-static sigma on a grid edge in every fold and the all-cal fit, and tau on an edge for the `slre` and
    `xgboost` folds and the all-cal fit (`floor-v2.json`, `adequacy.grid_edges`).
  - Diagnosis (`dry/adequacy-v2.md`): the unrestricted FIR has a terminal lobe that can absorb the truncated tail and
    poorly excited lags (normalised condition number about 34,000), and no stable ERA order at the probed Hankel
    depths reaches 0.1 K. A stable modal fit on the same five inputs predicts within the noise scale.
- **Amendment 1 to the dry identification plan (22 Nov 2026, agent for the student; before any bar).** Reason: no
  FIR-to-ERA candidate passes L87 on the warm traces (above). What changes:
  1. **Plant.** Each of the five warm input directions drives a bank of four first-order modes,
     `z[k+1] = a z[k] + (1 - a) u[k]` with `a = exp(-dt / tau)`, giving a 20-state plant with the same `Plant`
     interface. The time constants follow a rule fixed on train data only: one slot (0.5 ms), then `tau1 / 16`,
     `tau1 / 4` and `tau1`, where `tau1` is the median three-point decay estimate of the train programs' preamble
     slot-end rises (spacing 25 ms, ending at 150 and 175 ms). The readout is a ridge fit (1e-5, normalised columns)
     to the train traces. The plant is stable by construction. The FIR/ERA fit stays in the record as a diagnostic.
  2. **Checks kept, thresholds unchanged.** Train prediction RMSE at most 0.1 K; leave-one-train-program-out at most
     0.1 K per program (readout refit, poles held fixed: a conditional check, stated as such); every selected setting
     interior to its grid. On a fixed stable pole bank, the model-only tail and gain checks only describe the
     fitted decay, so both also require independent validation against a step deck (item 3), with the same 10% limits.
  3. **Independent step deck (train-side, new solves), fixed in `dry/step-deck.md` before any step result.** Six
     solver units: a reference held at the train-mean map and one signed step per retained direction (top die fixed,
     nonnegative bins), each 310 ms preamble plus a 260 ms level (six times `tau1`), with no state carried between
     units (as fixed in `dry/step-deck.md`: a 620-slot preamble and a 520-slot level). The empirical impulse comes from the reference-subtracted lagged step. Checks, all at 10% or 0.1 K:
     the last-ten impulse tail at 192 and 256 slots, on both the measured system and the model; gain convergence at
     256/512 slots on both, plus the original 192/384 pair on the model (the measured system is not held to 192/384
     because a pure 42.9 ms mode already moves 10.7% there, so that check would fail on physics alone); model against
     measured gain at 256 and 512 slots and at the plateau; late and post-5 ms prediction residuals; a usable signal
     and a flat plateau in every direction. Every model-to-system gain-agreement and residual limit holds both pooled and
     in each direction separately, so one badly fitted direction cannot hide in the pool; gain convergence is pooled. The reference is also checked in absolute
     kelvin against the pinned warm steady record (strictly below 0.05 K at handoff and after), because subtraction
     would cancel a shared baseline error. Predeclared control that must fail: a three-mode bank without `tau1`
     (predicted final-window discrepancy 0.95 K pooled, 0.63 K in direction 4). If it passes, adequacy stays open.
     Cost: 6,840 slots, about 47 min at 0.41 s per slot (`dry/record/cost-v1.json`), starting with a 15.6 min pilot
     of the reference and direction 4 (the weakest). The pilot vetoes the rest unless both units are valid, the
     absolute check passes, the measured-system and model checks pass on that direction, the control fails there,
     and measured cost fits the booking.
  6. **Reported diagnostics (not pass/fail; `dry/step-deck.md`).** Residual autocorrelation and input
     cross-correlation against Bonferroni 99% white-noise bands (Ljung); a five-mode parsimony check (adding
     `tau1 / 2`; the four-mode bank is flagged if either pooled RMSE improves by more than 0.01 K); Kalman NIS on
     the cal recipes and NEES on the five retained coefficients. Sensor quantisation is outside the 0.1 K Gaussian
     noise model and outside this validation's scope.
  4. **Retuning.** Kalman tau and quasi-static sigma are retuned on cal for the new plant over declared grids that
     extend past the previous edges (tau 0.25 to 320 ms, sigma 0.05 to 1,000 K). The rail-only limit is not an
     allowed quasi-static setting. If a fold still selects a grid edge, the interior check fails and the comparison
     stays uninterpretable. Admitting a rail-only baseline would change the comparison, so it is left to the owner.
  5. **Unchanged:** the 310 ms preamble, scoring after the first 5 ms, paired observation draws, the sealed test
     split, the decision-rule form below and the open L76 near-miss check.
  - Seen before this amendment (`dry/direct_probe.py`, record `dry/record/direct-probe-v1.json`): measured `tau1`
    42.9 ms (range over train sites and ends in the record). Rule poles: train RMSE 0.034 K, leave-one-out
    0.031-0.057 K, cal prediction 0.031-0.033 K. The exploratory poles of `adequacy-v2.md` (0.5, 3, 12, 43 ms) give
    0.039 K, 0.035-0.060 K and 0.035-0.037 K. The impulse tail (1.7%) and the 320-to-384 gain change (0.8%) describe
    the fitted decay and validate nothing. A tuning probe on the exploratory plant found interior tau but one
    quasi-static fold (`xgboost`) at the rail-only limit (`adequacy-v2.md` section 2, not yet a scripted record);
    floor-v3 records the retuning.
- **Amendment 2: exciting train stimuli (22 Nov 2026, agent; owner delegated the choice: "do your recoms"; before any
  bar).** Reason: the step-deck pilot vetoed the frozen plant on direction 4's gain (`dry/deck-pilot-v1.md`). A
  solver-free probe on the pinned train traces ([dry/record/excite-probe-v3.json](dry/record/excite-probe-v3.json);
  v1 and v2 are kept, see the script's docstring) shows that the real train inputs leave **every** direction's DC
  gain poorly determined, not only direction 4. Dropping one train program changes a direction's gain vector by
  40–217% of its norm (`loo_max_gain_change`). The slowest mode's regressor is nearly collinear with the faster
  ones (uncentred variance inflation 36–68,704, `slow_mode_vif`). A planted plant with the frozen structure,
  refitted from the real train inputs alone, misses the DC gains by 8–46% (`designs[0]`). Option 2 is chosen over scoring a subspace (option 1), which would leave the same weakness in the
  four other directions, and over regularising (option 3), which would hide it. What changes:
  1. **Stimulus units (new train-side solves).** Six units, seeds 100–105, each with the 620-slot train preamble and
     then 1,040 slots of stimulus. In each direction the level is one of {−a, 0, +a}, with
     a = 0.5 × |deck q| (0.015, 0.04, 0.045, 0.0325, 0.0325 W). Each level is held for a uniform random dwell of
     160–520 slots (80–260 ms, about 2–6 tau1), drawn independently per direction. A level change is accepted only
     if every buried bin stays nonnegative; the top die stays fixed (`excite_probe.dwell_stimulus`). At 0.75 |q| that
     check pinned directions 2 and 4 at zero for whole units (record v2), hence 0.5. These are not the deck's inputs:
     the deck holds one direction at |q| for 520 slots, while the stimuli move all directions together on random
     dwells at 0.5 |q|. The sequences are hashed in the probe record (`designs[3].stimulus_sha256`); the solver units
     must reproduce those hashes.
  2. **Consumers.** Stimulus traces enter only the readout fits of the full and reduced plants. P0 and D (pins
     `8c825afb…`, `e32301c7…`), the tau1 rule, `sensor_ref`, the coefficient process prior and all cal tuning stay
     on the 12 real train programs. In the leave-one-out check, each real program is left out once with the
     stimulus units always in training. Leaving out each stimulus unit once is reported only.
  3. **Excitation criterion, checked on the generated sequences before solving.** In every unit, every direction is
     nonzero for at least 10% of the stimulus slots. Planted recovery must miss every direction's DC gain by at most
     5%. Here planted recovery means truth A, the v1 frozen readout, refitted from the real train inputs plus all six
     units at 0.1 K noise, taking the median over noise seeds 1000–1004. The six-unit row gives a minimum nonzero
     share of 0.14–0.38 per direction (`unit_nonzero_share`) and misses of 0.3–3.0% (`designs[3]`), with the lowest
     bin at 0.44 mW. As a stress row, not a criterion: with 20% of each gain moved into an unmodelled 3·tau1 mode,
     the misses are 5.6–11.2%. With four units, direction 3 misses by 27% in that stress row, so six are used. The
     deck is what tests structure.
  4. **Re-freeze and re-pilot.** Freeze into a new `runs/step-deck-v2` and keep v1. The deck plan depends only on P0,
     D and q, so v2's `plan.json` and loads must hash equal to v1's. The measured `ref` and `d4` units are then
     reused by sha256 and re-scored against the v2 freeze, with no new deck solves, the same receipt rule and the
     same limits. A plan hash mismatch stops the re-pilot until it is explained.
  5. **Stop rule.** If pilot v2 vetoes, no third stimulus design is tried. The choice goes back to the owner between
     option 1 and option 3.
  6. **Cost (prior, measure on the first unit).** 6 × 1,660 slots at 0.41 s per slot comes to about 68 min. The peak
     is about 1.6 GB (the v1 pilot units: 441–444 s, 1.55 GB, `dry/deck-pilot-v1.md`). It runs under the heavy slot in
     the pinned G94 image.
- **Amendment 3: reported activity-channel arms (22 Nov 2026, agent; owner "go ahead and run it" on the proposal to
  compare activity channels; before any bar, before any arm runs).** Reason: the gated comparison fixes one channel
  (rail at 2%), so the gate says nothing about how much a better activity channel would help. These arms are
  **reported only**; the gated arms, channel, bar and decision rule are unchanged.
  1. **Rail-noise sweep.** The quasi-static and Kalman arms rerun with the rail error at 0, 1, 5 and 10% of the slot
     total (2% is the gated arm), same draws and child streams, the estimators told the matching error.
  2. **Oracle regional channel.** Each slot observes the true power of each of the 16 G81b placement regions of the
     buried die (the same 4 × 4 grid as G84's region shares), with Gaussian error at 0 and 2% of each region's value.
     This is an upper bound on any on-chip meter at that resolution, not a meter.
  3. **Imported-meter regional channel (only if G79p reaches a cal error model).** The regional channel with the
     error model G79p measures on held-out cal OpenSTA windows (per-region bias, spread, cross-region covariance),
     drawn from its own child stream. The meter itself is not run over the dense timelines: between OpenSTA windows
     the truth is G84's toggle-scaled model, so a toggle meter scored against it would be circular
     (`../g79p/draft.md`, "Coverage limit").
     *23 Nov 2026 (owner "drop it"): arm 3 dropped with G79p; its dry meter matched but did not beat the regional
     toggle counters (`../g79p/dry/record/README.md`). Arms 1, 2 and 4-5 stand.*
  4. **Cost.** These arms reuse the truth temperature traces; no new thermal solves. Filter and estimator time only,
     to be measured on the first arm.
  5. **Reading.** Ranked by held-out buried-bin power RMSE with paired differences against the gated rail-2% arm.
     None of these can change the verdict.
- **Amendment 4: quasi-static rail-only endpoint (23 Nov 2026, agent under the student's delegation of 23 Nov, "do
  the rest and finish the task graph without me having to prompt you"; after floor v3, before any bar).** Reason:
  floor v3 (`runs/floor-v3/record.json`) fails adequacy only on the interior check: the `xgboost` fold's
  quasi-static sigma sits at the 1000 K grid edge while every other fold and all-cal pick 3-10 K. `adequacy-v2.md`
  §2.3 showed this fold's score improves monotonically towards the rail-only limit, so no wider finite grid makes it
  interior, and flagged admitting that limit as a separate decision. Change: the quasi-static sigma grid gains a
  closed endpoint, sigma = infinity, evaluated exactly as the rail-only estimator (temperature readings carry no
  weight; rail uncertainty unchanged). Selecting it counts as interior for the quasi-static arm only; the Kalman tau
  grid keeps the strict interior check. This can only help the baseline arm, so it cannot inflate the Kalman gain.
  Floor v3b reports the paired comparison under both grids. The decision rule below is unchanged: floor v3 gives a
  13.3% mean reduction with a program-bootstrap lower bound of -6.5% (between-program SD 26.9 pp over 4 programs),
  so the dry data would not pass it.
- **Decision-rule form:** PASS needs a paired mean reduction of at least 10% in held-out buried-bin power RMSE, with the one-sided 95% lower bound above 0. Whether 10% can fail on the dry data (L76) is checked after the dry noise floor; the threshold may then rise, never fall.

## Lints checked · A1–A25

| Lint | Design response |
|---|---|
| A1 | Separate complete, failed, interrupted and absent units, and identify missing observations separately from genuine zeros. |
| A2 | Inventory program groups, sites, rows and required arms against independent source manifests before scoring. |
| A3 | Use the canonical G84 grid, K, W/bin and seconds. Convert counters and coordinates at ingest. |
| A4 | Use disjoint G84 groups and common masks, power bins, inputs and draws for the paired score. |
| A5 | Preserve program, trace, seed, die, site and source-window identities through every output. |
| A6 | Put ID, filters, trace contracts and scoring in the package. Keep gate CLIs thin. |
| A7 | Reuse split/site/bin and paired-statistic logic. Share one time alignment for all arms. |
| A8 | Run through explicit entry points with passed-in settings and data. |
| A9 | Freeze one manifest for solver, time grid, populations, sensor and activity model, and fit. |
| A10 | Record full-grid per-unit time, memory and bytes at both steps and budget the planned units from measurements. |
| A11 | Use a detached slot-held batch with watchdog and a deadline that leaves time to save records. |
| A12 | Reserve RAM via the shared slot system. Run a machine-wide resource measurement only under its exclusive lock. |
| A13 | Preflight bundled inputs and record image/dataset identifiers on any hosted run. Publish complete outputs only. |
| A14 | Keep the archive and G94 frozen. Write dated, versioned dry and gated receipts beside prior attempts. |
| A15 | Verify any streamed site reducer and package extraction against the original full-field readback on real dry data. |
| A16 | Isolate truth trajectories and scoring units. Record individual failures and check full required coverage at evaluation. |
| A17 | Resume only hash-matched completed units, save atomically as units finish and require the final end marker independently. |
| A18 | Before host offload, reproduce solver tests and one pinned local site/time case. |
| A19 | Check 3D-ICE numeric timing, corrected HotSpot capacitance/init/trace cadence and the PACT path's slot handling in the converters. |
| A20 | Save site traces and required diagnostics. Reuse truth across sensor-noise draws and benchmark sparse operations before increasing resource caps. |
| A21 | Name the OpenTSense PACT integrator and HotSpot correction. Validate timing, plant response and the filter against an analytic small case. |
| A22 | Pin the mesh, bin boundaries, sensor cells and dimensions before writing truth or fit inputs. |
| A23 | Check row-end, pulse, lag, coordinate and counter-window semantics against the data before the protocol freezes. |
| A24 | Bundle package code and every required data path, including untracked G81b timelines and the independent counter logs. Check them before a long unit. |
| A25 | Cite G94 timings, 1-D values and archived behavior to source paths. Label projections as estimates and record dry evidence before fixing a bar. |
