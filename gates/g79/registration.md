# G79: does an identified Kalman filter improve transient power estimates? (RQ2)

Protocol dated **23 November 2026**, after the [draft](draft.md) (Amendments 1-4), the full step deck
([dry/deck-full-v2.md](dry/deck-full-v2.md)) and floor v3/v3b ([dry/floor-v3.md](dry/floor-v3.md)), before any
G84 test trace is opened or solved. The decision rule is the draft's (unchanged since 20 Nov). Everything else was
fixed by the agent under the student's delegations of 20 Nov (goals.md decision 15) and 23 Nov ("do the rest and
finish the task graph without me having to prompt you").

## Question

On the G71 `3d` stack with 3D-ICE truth, sparse buried-die sensors and 2% per-die rail telemetry, does the
identified four-mode Kalman filter estimate held-out buried-bin power with a lower RMSE than the calibrated
quasi-static Bayesian estimator?

## Frozen before the test

| Item | Value | Pin |
|---|---|---|
| Plant | four-mode modal bank, readout fitted on 12 train programs + 6 stimulus units | `runs/step-deck-v2/plants.npz` sha `32d273d5…`, `freeze.json` sha `4bbd0ae4…` |
| Basis, prior, sensor offset | P0, D, prior, sensor_ref of the train freeze | `freeze.json` `p0_sha256`, `d_sha256`, `sensor_ref_sha256` |
| Kalman tau | 40 ms | floor v3b `recipe_selected_on_all_cal` |
| Quasi-static effective sigma | 6 K | floor v3b `recipe_selected_on_all_cal` (grid with the rail-only endpoint, Amendment 4) |
| Rail channel | 2% of the train-mean die total, stated to both arms | draft decisions, 20 Nov |
| Truth | 3D-ICE 4.0 in the pinned G94 image, same converter, step, preamble (620 slots, 310 ms) and slot mapping as truth-v2 | `dry/record/truth-v2.json` key |
| Score | buried-bin power RMSE per slot after 5 ms, as `floor.paired_scores` | `dry/floor.py`, `dry/floor_v3.py` at their queued hashes |

## Test cases

G84's test groups `matmult-int`, `md5sum`, `nsichneu`, `qrduino` (pinned `programs_by_split`), each its full G81b
window sequence as one causal trace, built and solved exactly as the train/cal traces were. Final noise seeds
**71-80** (disjoint from tuning 51-53 and floor 61-70), ten paired draws per program, the same child streams for
both arms (L56).

## Decision rule

Per program, average the paired per-draw reduction `100 × (RMSE_QS − RMSE_Kalman) / RMSE_QS` over the ten seeds;
weight the four programs equally.

**PASS:** mean reduction **≥ 10%** and the one-sided 95% program-bootstrap lower bound **> 0** (`floor.summarize`).
**FAIL:** a valid comparison that misses either. **INCONCLUSIVE:** a missing or failed unit, a pin mismatch, a
failed alignment or analytic control, or truth outside the train/cal adequacy envelope (test-trace preamble handoff
error ≥ 0.05 K against the pinned warm steady record).

Noise-floor check (L76): 3 × the paired sweep SD (1.25 pp) is 3.75 pp, under the 10% margin.

## Seen before registration and prediction

Floor v3b on cal (`dry/record/floor-v3b.json`): mean +13.3%, lower bound −6.5%, between-program SD 26.9 pp, with one
cal program (depthconv) at −19.8%. **Prediction: FAIL on the lower bound**, unless the four test programs are much
more alike than the cal programs.

## Reported only

Per-program RMSE for both arms; NIS/NEES; temperature-only arm if it runs on the same draws; Amendment 3 arms 1-2
(rail-noise sweep 0/1/5/10%, oracle regional channel 0/2%) on the same truth. The BPI-style baseline named in the
20 Nov decisions is not implemented and is not run (dated here, 23 Nov; it was never part of the gated comparison).

## Cost

Truth: 4 units at about 445-620 s each and ≤ 2 GB (deck and stimulus receipts), one heavy slot. Scoring: about 20 s
on the host (floor v3b).

## Lints

A4 (populations from G84's split), A14 (new run directory, append-only), A15 (frozen code at queued hashes), A16/A17
(per-program truth units with resume), A25, L56 (paired child streams), L76 (noise floor above), L87 (residual
diagnostics reported).
