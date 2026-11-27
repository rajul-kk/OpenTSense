# G79 independent step deck

22 November 2026 · Amendment 1, item 3 · Design fixed before step results

Validate the train-fitted four-mode plant on controlled loads on the pinned G79 3D-ICE 4.0 stack. Freeze the basis, warm references, pole rule, ridge, both plants, and deck manifest before reading any step response. The deck supplies evidence for dry adequacy. [Amendment](../draft.md#L176) · [Fit and pole rule](direct_probe.py#L24) · [Recorded poles](record/direct-probe-v1.json#L62)

## Train-only inputs

Use the pinned truth-v2 record for the G84 stack, bin order, ordered site IDs, cadence, and train inventory. Select the 12 train programs from its plan before opening array files. For each, verify and read only `dry/traces/<program>.npz` and `runs/truth-v2/<program>.npz`, using the workload hash and the completed unit's site hash and row metadata. Reuse the individual-unit guards in `truth.read_unit`. Do not call the batch `floor.load_truth` or `floor.prepare` paths. They open or process cal arrays. Do not open cal/test workload or site arrays, the G84 suite case archive, or the old cost or warm-pilot workload arrays. The archived cost record is used only for scheduling. Floor-v3 cal diagnostics may use cal traces after the deck inputs and plants are frozen. [Train inventory and truth key](record/truth-v2.json) · [Unit guards](truth.py#L124) · [Batch reads](floor.py#L61) · [Batch preparation](floor.py#L365) · [Cost provenance](../draft.md#L97)

Compute `P0` as the train-slot mean power map in W/bin, top then buried. Stack the train maps for `floor.incremental_prior` with the per-die rail rows to obtain `D`, whose columns are the buried rail direction and four train principal directions. Project the train increments with `(P − P0) @ D`. Apply `floor.workload_signal` to the train site rises above ambient, subtract the mean train handoff sensor rise, and sample the workload at slot ends without noise. Compute `tau1` from the lagged train preambles with the recorded three-point rule. Fit the full and reduced plants to the same train inputs and site targets with the normalized-column ridge of 1e-5. Hash the full-precision `P0` and `D` as row-major little-endian float64 arrays, and pin the sensor offset, poles, ridge, fitted matrices, ordered loads, and solver inputs in the manifest. Reject mismatched inputs before solving. [Train mean](preamble_pilot.py#L37) · [Warm basis and sensor offset](floor.py#L365) · [Fit and decay rule](direct_probe.py#L24) · [Array pins](#reproduce-the-preflight)

## Loads and initial state

For zero-based direction `j`, use the constant map `P0 + q[j] D[:, j]`. Keep the top map at `P0`. The q column declares the signed stimuli in the pinned basis. The minima and RMS values are train-only preflight calculations. [Power lift](cost.py#L97) · [Preflight calculation](#reproduce-the-preflight)

| Direction | Signed step q (W of coefficient) | Minimum buried-bin power (W) | Predicted final-window site RMS (K) |
|---|---:|---:|---:|
| 0, buried rail | −0.030 | 0.005563 | 1.056 |
| 1 | +0.080 | 0.004829 | 0.385 |
| 2 | −0.090 | 0.002443 | 0.173 |
| 3 | −0.065 | 0.003917 | 0.165 |
| 4 | +0.065 | 0.003071 | 0.162 |

Direction 0 raises total buried power by 0.300 W. The other directions redistribute buried power at constant total to numerical precision. Directions 2–4 use 1.17×, 1.38×, and 3.35× their respective same-sign train extrema to make weak responses measurable. These three amplitudes are extrapolations in coefficient space. A pass supports the tested single-direction levels about `P0`. Opposite signs, mixed directions, and other operating points remain outside this deck's coverage. Verify nonnegative bins, fixed top power, and reconstruction of the signed coefficient from each map before conversion. Use the declared maps at full precision. [Preflight calculation](#reproduce-the-preflight)

Use **six independent solver units**. The reference stays at `P0` throughout. Each perturbed unit starts with the same **310 ms (620 slots)** preamble at `P0`, followed immediately by **260 ms (520 slots)** at its signed level. The hold exceeds six times the recorded `tau1` (257.30 ms). Each unit is an uninterrupted transient from the declared ambient state. Match every raw preamble site row of each perturbed unit to the reference. A prefix mismatch invalidates the unit. Preserve physical times, signed coefficients, ordered site IDs, bin-map hashes, and planned row counts. [Warm-start decision](../draft.md#L149) · [Recorded decay](record/direct-probe-v1.json#L2) · [Truth grid and preamble](record/truth-v2.json)

### Absolute reference check

Before subtraction, verify the archived `preamble-v1.json` against the pin in `truth.py` and require its complete, passing record to match the deck's stack, ambient, `P0`, and ordered sites. Read the raw absolute-K vector from `runs/preamble-v1/steady.npy`, checking the actual bytes against `runs.steady[0].sites_sha256` and requiring a finite row in the recorded site order. Reconstruct the pinned 310 ms handoff vector as the steady vector plus `comparison.handoff_minus_steady_K[0]`.

Require both the maximum site difference at handoff from that pinned handoff vector and the maximum site difference from the steady vector over handoff and **every** subsequent raw reference row to be **strictly below 0.05 K**. Use the preamble check's boundary rounding. Report both maxima and their site/time locations. Missing or mismatched evidence invalidates the reference. A valid limit miss leaves adequacy open and vetoes the pilot. This check detects a shared baseline error that reference subtraction would cancel. [Record pin](truth.py#L29) · [Steady array pin](record/preamble-v1.json#L365) · [Handoff and limit](record/preamble-v1.json#L446) · [Boundary convention](preamble_pilot.py#L52)

## Empirical response and L87 checks

Use the truth-v2 grid of 0.125 ms solver rows and 0.5 ms slots. Apply `floor.slot_truth` to the above-ambient rises of each **whole unit** with the 1 ms sensor lag and right-end row hold. Subtract the lagged reference at matching slot ends. The deck adds no sensor or rail noise. The floor models additive Gaussian temperature noise at 0.1 K standard deviation. Sensor quantisation is outside that model and outside the scope of this validation. [Truth grid](record/truth-v2.json) · [Sensor settings and hold](floor.py#L42) · [Floor draws](floor.py#L187)

For zero-based post-handoff slot `k`, take solver row `(620 + k + 1) × 4 − 1`. The first step sample is at 0.5 ms after handoff. Call the measured step-minus-reference array `R[k, site, j]` in K, and define `S[k, site, j] = R[k, site, j] / q[j]` with the signed coefficient. `markov_from_steps(S)` gives `h_sys[0] = S[0]` and `h_sys[k] = S[k] − S[k−1]` thereafter. Reject missing, shifted or nonfinite rows and enforce the helper's first-row check. Preserve both raw and differenced traces. [Handoff convention](floor.py#L83) · [Step-to-impulse helper](../../../opentsense/estimate/dynamic.py#L47)

Let `G_h(N) = sum(h[0:N], axis=0)` and compute `h_model` with `Plant.markov`. Norms are Euclidean, including the Frobenius norm for the pooled sites × directions matrix. Directional norms use only that direction's site vector or impulse lags. Use unrounded scores and treat zero or nonfinite denominators as invalid. Report pooled and directional values. Apply the stated requirements before interpreting the paired power comparison. [Original checks and denominators](floor.py#L269) · [Model gains](../../../opentsense/estimate/dynamic.py#L34) · [Amendment](../draft.md#L184)

| Check | Definition and rule |
|---|---|
| Impulse tail | Divide the norm of `h[N−10:N]` by the norm of `h[0:N]`. Require the pooled ratio **<10%** at `N = 192` and `256` for the system and model separately. |
| Finite-horizon gain convergence | Divide the norm of `G_h(L) − G_h(H)` by the norm of `G_h(H)`. Require the pooled ratio **≤10%** at `H/L = 256/512` for the system and model, and at `192/384` for the model. Report the system's `192/384` result. |
| Model agreement at both horizons | At `N = 256` and `512`, divide the norm of `G_model(N) − G_sys(N)` by the norm of `G_sys(N)`. Require **≤10% pooled and in every direction** at each horizon. |
| Plateau validity and model agreement | Use the final 52 samples, the last 10% of each hold. Require the across-site RMS of the mean **unscaled K** rise to be **≥0.1 K** in each direction. Compare the two half-window means of `S`, scaling the difference by the first-half norm, and require drift **≤10% pooled and in every direction**. Let `G_plateau` be the final-window mean of `S`. Divide the norm of `Plant.steady_gain() − G_plateau` by the norm of `G_plateau`. Require **≤10% pooled and in every direction**. |
| Prediction residuals | Predict from zero increments with the signed input. Require RMS of prediction minus `R` **≤0.1 K pooled and in every direction**, separately on the **final 52 samples** and on the slots strictly after 5 ms (`k ≥ 10`). |

### Floor-v2 check → deck replacement

Keep all original FIR/ERA outcomes as diagnostics. The modal train and conditional LOO checks, independent deck and control checks, and cal interior check must all pass for adequacy. [Floor-v2 implementation](floor.py#L269) · [Recorded outcomes and limits](record/floor-v2.json#L2791) · [Modal prediction and LOO](direct_probe.py#L51) · [Retuning amendment](../draft.md#L200)

| Floor-v2 check | Deck replacement or retained requirement |
|---|---|
| FIR tail **<10%**, last 10 taps divided by the norm of all 192 taps | Apply the same statistic to the measured and modal impulses at 192 and 256 slots, using each impulse's norm through the stated horizon. The independent measurement tests support beyond a tail imposed by stable poles. |
| FIR and selected ERA train RMSE **≤0.1 K**, sum of squared K residuals divided by all fitted train slot × site cells before square root | Apply the same full-workload RMSE limit to the four-mode plant. The old FIR and ERA fits remain diagnostic. The deck adds independent final-window and post-5 ms RMSE over their respective scored cells. |
| Every selected ERA order and omitted train program required a complete stable FIR/ERA refit and **≤0.1 K** RMSE over that program's workload slot × site cells | Keep complete per-program coverage, stability and the same RMSE limit and denominator. Refit only the readout and hold the pole bank, basis and warm references fixed. This is conditional train LOO. |
| Gain change **≤10%** across separate 192/384 fits. FIR denominator was the 192-tap gain norm. ERA denominator was the short-fit realized steady-gain norm. | Use the same limit on finite sums of a fixed response with the short-sum norm as denominator. Require 256/512 for both arrays, and also 192/384 on the model. Report measured 192/384. Add independent model-to-system gain checks using the measured gain norms. |
| Every selected order, Kalman tau and quasi-static sigma interior in every fold and all-cal. No horizon or denominator. | Keep the interior requirement for tuned tau and sigma on the declared floor-v3 grids. The fixed modal order has no tuning grid. |

The original 192/384 pair is 96/192 ms. The measured 256/512 pair is 128/256 ms. For the recorded `tau1 = 42.8826 ms`, let `a = exp(−dt/tau1)`. A single-mode impulse is proportional to `a^k` and its finite gain to `1 − a^N`. This gives last-ten ratios of **5.49%** at 192 and **2.59%** at 256, and gain changes of **10.66%** at 192/384 and **5.05%** at 256/512. The newer measured pair retains the doubling convention and was chosen before the solves because the old pair would reject even that ideal mode. At 260 ms the predicted remainder is **0.23%**. The final-window half-to-half drift is **0.096%**, and the plateau mean is **0.32%** below the infinite gain relative to that plateau. Other modes and cancellations can change the measured result. A valid miss leaves adequacy open. Preserve the traces and identify whether support, model agreement, signal, or drift failed. Predeclare any later change in a dated amendment for a new validation run. [Recorded decay](record/direct-probe-v1.json#L2) · [Original horizons](record/floor-v2.json#L2801)

## Failing control

Remove `tau1` and refit the three-mode bank `{dt, tau1/16, tau1/4}` with the same train inputs and ridge. Score the same signed steps against the same valid measured data. The control counts as failing if its settled-gain error exceeds **10%** or its **final-52-sample** prediction RMSE exceeds **0.1 K**, using the full plant's denominators and pooled and per-direction rules. A post-5 ms-only miss or invalid unit gives no control evidence. If the control clears both criteria, adequacy stays open. [Amendment item 3](../draft.md#L188) · [Gain and residual rules](#empirical-response-and-l87-checks)

Train-only preflight gives the reduced fit **0.144 K** train RMSE and a **163%** settled-gain difference relative to the full fit's gain norm. The predicted final-52 RMS gap is **0.946 K pooled** and **0.627 K in direction 4**. The post-5 ms values are **0.907 K** and **0.618 K** respectively. These are between-plant predictions. Require an observed miss on the new traces. The paired power comparison retains its own L76 near-miss check. [Preflight calculation](#reproduce-the-preflight) · [Paired decision rule](../draft.md#L213)

## Cost and one-level pilot

| Work | Slots | 0.125 ms rows | Planning time |
|---|---:|---:|---:|
| Each unit, preamble included | 1,140 | 4,560 | 467 s (7.8 min) |
| Pilot, reference and direction 4 | 2,280 | 9,120 | 15.6 min |
| Complete deck, pilot included | 6,840 | 27,360 | 46.7 min |

Multiply the load-plan slots by the rounded 0.41 s/slot from the depthconv conversion, solve and parsing record. Run serially with one scratch tree at a time. Scaling 304 MB from 405 slots gives about 0.86 GB scratch per unit. The 310 ms warm pilot measured about 1.58 GB container peak and 0.77 GB scratch on 1,025 slots. Measure the new unit before booking the remainder. [Load plan](#loads-and-initial-state) · [Cost breakdown](record/cost-v1.json#L27) · [Warm cost record](record/preamble-v1.json#L389)

**Pilot veto.** Run the reference and direction 4, the weakest predicted column. Proceed to the remaining four directions only when both units are valid, the absolute baseline passes, the measured-system and full-model deck checks pass on that column, the reduced bank fails either its settled-gain limit or its **final-52-sample** RMSE limit on that column, and RAM, scratch and measured cost fit the booked budget and runner timeout. Otherwise stop and retain the pilot record. Use measured cost to re-budget the remaining units before booking them. Record stage wall times, peak container RAM including file cache, scratch and retained bytes, actual row counts and timestamps, and the baseline, prefix and alignment checks. Reuse the passing pilot units only on exact input and output hash agreement. Require all six units in the final inventory. [Control rule](#failing-control) · [Runner and row guards](cost.py#L136) · [Timeout](cost.py#L42) · [Gate record rules](../draft.md#L51)

## Reported validation diagnostics

Freeze these settings before reading deck or floor-v3 cal diagnostics. Record flags and unavailable results alongside the dry adequacy record. The pass/fail requirements are the baseline, L87 and control checks above.

### Residual autocorrelation and input correlation

Use observed minus predicted site temperature residuals from the frozen four-mode plant. On cal use noise-free, train-handoff-centred site targets and the full workload for each program. On the deck use `R` minus the predicted signed step over the full 520-slot post-handoff hold for each direction. Centre on the paired support when computing each Pearson correlation. Compute residual autocorrelation at positive lags 1–50 and correlation of `e[k]` with each observed input coefficient `u[k−lag]` at lags 0–50. The maximum lag is 25 ms, matching the preamble decay-rule spacing on the 0.5 ms grid. Keep cal pairs within their program's workload. For the deck, keep residuals post-handoff and take the corresponding lagged input from the declared preamble and hold, with zero increments during the preamble. Test only the driven coefficient for each direction. Mark constant regressors, including zero-lag deck inputs, and zero-variance residuals as unavailable. Report those counts. [Fit targets and timing](floor.py#L383) · [Decay spacing](direct_probe.py#L24) · [Deck response](#empirical-response-and-l87-checks) · [Ljung, System Identification](https://search.worldcat.org/isbn/9780136566953)

Use separate **nominal 99% simultaneous reference bands** for cal and for the complete deck. Each family includes both statistics across all computable program/direction, site, input and lag combinations as applicable. Use Bonferroni two-sided tails `0.01/(2M)` for `M` computable correlations, with no pooling across sites. For autocorrelations use the Gaussian white-noise approximation with standard error `1/√n` for `n` paired observations. For input correlations with fixed nonconstant regressors, map the Student-t critical value `t` with `n−2` degrees of freedom to `t/√(t²+n−2)`. Report the bands, signed correlations and exceedances. These diagnostics can reveal systematic model error. Deterministic solver traces, a single deck transition and the shared reference limit the statistical interpretation. Exceedances are reported and do not veto adequacy. [Ljung, System Identification](https://search.worldcat.org/isbn/9780136566953) · [Deck design and shared reference](#loads-and-initial-state)

### Modal parsimony

Add `tau1/2`, the geometric midpoint of `tau1/4` and `tau1`, to the same train-only rule. Fit the five-mode readout with the same inputs, targets, references and normalized-column ridge. Compare the four- and five-mode banks on identical clean cal workloads and conditional train LOO, refitting each readout on the same retained train programs in each omission. Compute pooled RMSE over all workload slot × site cells separately for cal and LOO, and report the matched differences by program. Flag the four-mode bank as **not parsimonious** if the larger bank improves either pooled RMSE by **more than 0.01 K**, a declared practical margin of one tenth of the floor noise scale. Report the flag and both improvements. The deck uses the frozen four-mode plant because this diagnostic uses cal evidence and measures prediction rather than independent step support. [Pole rule and readout](direct_probe.py#L24) · [Conditional LOO](direct_probe.py#L74) · [Noise scale](floor.py#L44)

### Floor-v3 filter consistency

Use each cal program's held-out-from-tuning recipe and the same paired floor draws as the power comparison (seeds 61–70). Evaluate at the existing post-5 ms score slots. For Kalman NIS, save the pre-update innovation `ν = obs − H z⁻` and its covariance `S_y = H P⁻ Hᵀ + R_obs`. Report `νᵀ S_y⁻¹ ν` for the joint site and rail observation actually used. For NEES, use the posterior coefficient estimate and the matching coefficient block of the Joseph posterior covariance. Set `e_c = ĉ − Dᵀ(P_truth − P0)` and report `e_cᵀ P_cc⁻¹ e_c`. This checks the five retained coefficients. Physical truth supplies no state in the fitted thermal modal coordinates. [Score mask and draws](floor.py#L180) · [Floor seed list](floor.py#L51) · [Fold and paired recipe](floor.py#L445) · [Kalman state and Joseph update](../../../opentsense/estimate/dynamic.py#L129)

For the quasi-static arm, report the analogous prior-predictive statistic using the per-slot prior mean and covariance, the steady observation operator and the tuned effective sensor variance plus stated rail variances. Also report posterior coefficient NEES under that arm's Gaussian approximation with the same projected truth. Compute the quadratic forms with linear solves. Record an individual statistic as unavailable if its covariance is missing or invalid. [Quasi-static update](../../../opentsense/estimate/dynamic.py#L202) · [Observation variances](../../../opentsense/estimate/dynamic.py#L139)

For a statistic of dimension `d`, report nominal central **95%** chi-square bands. Use the 2.5% and 97.5% quantiles of `χ²_d` for individual draws and of `χ²_(m d)/m` for the mean over `m` paired draw seeds at a fixed program and slot. Use the complete planned seed set for the mean. Mark it unavailable if any pair is missing. Keep arm pairing and report band coverage per program. Treat the bands as model reference bands because repeated draws share fixed workload truth and time slots are dependent. These consistency metrics are reported diagnostics. [Bar-Shalom, Li and Kirubarajan, Estimation with Applications to Tracking and Navigation](https://doi.org/10.1002/0471221279)

## Reproduce the preflight

Use the train-only path above with `OPENBLAS_NUM_THREADS=2`. Verify the truth-v2 run record SHA-256 `b974d7e68153f27b566be6ce40a6ccbd64073c95e587369a67870821f2085ca1` against the archived record. Require these SHA-256 values for the raw arrays in the declared format. [Truth record](record/truth-v2.json) · [Probe inputs and thread setting](record/direct-probe-v1.json#L102)

| Array | SHA-256 |
|---|---|
| P0 | 8c825afbe08cbe10a0d3b05686b8a300dc4df5aaf450ead1be1ca0a6b4a13e8b |
| D | e32301c717e321e859ac969ec579d7b22ddd1f5c4d0a4cfd9333f8b016668d59 |

Form `P0[:, None] + D * q` and take the buried-bin minimum in each column. For the range ratios divide the magnitude of q by the magnitude of the extreme train coefficient with the same sign. Fit both banks with `direct_probe.fit_plant` at the recorded rule poles. Form the signed predicted step arrays with `plant.markov(520).cumsum(axis=0) * q`. Take site RMS of the final-52 mean for the load table and RMS of the between-plant difference on each specified residual mask for the control. Divide the norm of the steady-gain difference by the full plant's gain norm for the preflight control comparison. The four-mode plant gives a **1.65%** impulse tail at 192, **0.78%** at 256, **6.30%** gain change at 192/384 and **3.07%** at 256/512. Direction 4 gives **8.16%** and **4.11%** at the two respective gain pairs. These figures come from the fitted impulse. [Fit and metrics](direct_probe.py#L37) · [Recorded rule fit](record/direct-probe-v1.json#L62) · [Gain definitions](#empirical-response-and-l87-checks)

## Lints checked

| Lint | Treatment |
|---|---|
| A1–A5, A22–A23 | Distinguish invalid and failed units. Verify split, inventory, site order, grid and signed maps. Use matched masks and denominators for comparisons. |
| A6–A9, A19–A21 | Reuse the shared grid, lag, basis, impulse and lift conventions. Pin the model and compare absolute reference temperatures with the independent warm steady record. |
| A10–A12, A16–A17 | Measure the full-grid pilot. Use the booked slot, serial solver units and watchdog. Record and hash each unit before resuming or declaring completion. |
| A14, A24–A25, L85 | Version records, declare train inputs and hash the underlying bytes. Cite recorded inputs, label calculations as predictions and preserve observed diagnostics. |
| L76 | Require a valid final-window or settled-gain failure of the reduced control at the pilot and for the completed deck. The paired power bar has its own near-miss control. |
| L87 | Document the replaced FIR and ERA checks. Require train and conditional LOO residuals, interior cal tuning, absolute baseline, independent tail and gain convergence, and pooled and per-direction gain agreement and residual checks. |
