# G79 step-deck pilot v1: veto (22 Nov 2026)

The pilot ran the reference unit and direction 4 under [step-deck.md](step-deck.md). Its receipt says **do not proceed**, for one reason: `deck_checks` ([record/deck-pilot-v1.json](record/deck-pilot-v1.json), `verdict`). By the veto rule, the remaining four directions are not run and the pilot record is kept.

## What held

| Check | Value | Limit | Source |
|---|---:|---:|---|
| Measured evidence valid (signal, drift, denominators) | true | | `measured_valid` |
| d4 plateau signal | 0.192 K | ≥ 0.1 K | `scored.signal_rms_K` |
| Plateau drift | 0.0011 | ≤ 0.10 | `scored.plateau_drift` |
| System tail at 192 / 256 slots | 0.0033 / 0.0024 | < 0.10 | `scored.system.tail` |
| System convergence 256/512 | 0.0027 | ≤ 0.10 | `scored.system.convergence` |
| Model tail at 192 / 256 slots | 0.0076 / 0.0036 | < 0.10 | `scored.model_decay.tail` |
| Model convergence 256/512 | 0.041 | ≤ 0.10 | `scored.model_decay.convergence` |
| Model RMSE, final 52 slots / after 5 ms | 0.097 / 0.084 K | ≤ 0.1 K | `scored.model.rmse_*` |
| Reduced control fails (settled gain / final RMSE) | 3.54 / 0.68 K | must exceed 0.10 or 0.1 K | `scored.control` |
| Absolute baseline: handoff / after | 0.0 / 0.017 K | < 0.05 K | `absolute` |
| Ref preamble equals d4 preamble | exact | | `preamble_exact` |
| Cost: unit wall ref / d4, peak RAM | 441 / 444 s, 1.55 GB | 1,800 s, 6 GiB | `cost_summary` |

## What failed

| Check | Value | Limit | Source |
|---|---:|---:|---|
| Full-model Markov-sum agreement, 256 / 512 slots | 0.472 / 0.504 | ≤ 0.10 | `scored.model.agreement` |
| Full-model settled gain against the measured plateau | 0.505 | ≤ 0.10 | `scored.model.settled_gain` |

The measured step response is clean and settles inside the horizon. The four-mode plant frozen from train data ([record/deck-freeze-v1.json](record/deck-freeze-v1.json), plants sha `f391c798…`, tau1 42.88 ms) is off by about half in direction 4's gain. Its RMSE stays under 0.1 K only because the d4 plateau is about 0.19 K. The RMSE limit alone does not catch a 50% gain error on the weakest column.

## Likely cause (diagnostic, not a gate result)

Training excitation per direction, as the train-input RMS of the prior-basis coefficients over the 12 train programs: 0.0356, 0.1233, 0.0354, 0.0119 and **0.0080 W** for directions 0–4. Direction 4 gets about 15× less training excitation than direction 1. The deck steps it by 0.065 W, about 8× its training RMS. These numbers come from a read-only script that reuses `deck.load_train_from_truth_v2`, `floor.incremental_prior` and `deck_score.train_traces`, the same path `freeze` uses. Plan-time coefficient reconstruction is exact (`deck.build_loads`, atol 1e-12), so input scaling between training and deck does not explain the gap. Unverified: the full-model gain errors in the other directions. The veto means they were not measured.

## For the owner

The deck did its job: independent validation caught a model the train-side checks passed. Any floor comparison that runs through this plant would partly measure plant error in the weak directions (L87). The options need the owner's choice before floor-v3:

1. Report direction 4 (and any other column below a train-excitation threshold) as unidentified, and score G79 on the identified subspace only.
2. Add persistently exciting training programs or stimuli (new train truth, a new dated amendment).
3. Regularise the identification toward the physical prior, and re-freeze and re-pilot as v2 (new files; v1 stays).
