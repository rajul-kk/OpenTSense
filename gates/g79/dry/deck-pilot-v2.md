# G79 step-deck pilot v2: proceed (23 Nov 2026)

Amendment 2 ([../draft.md](../draft.md)): six stimulus units (seeds 100-105, `runs/stim-v1`) enter only the readout
fit of the four-mode plant; `P0`, `D`, `tau1`, poles and `sensor_ref` stay on the 12 train programs. The pilot
re-scores v1's measured ref and d4 units (reused by sha256, no new solves) against the new freeze. Sources:
[record/deck-freeze-v2.json](record/deck-freeze-v2.json) (plants sha `32d273d5…`, tau1 42.88 ms, same as v1) and
[record/deck-pilot-v2.json](record/deck-pilot-v2.json) (`proceed: true`, `reasons: []`). v1:
[deck-pilot-v1.md](deck-pilot-v1.md).

## Pilot checks, direction 4

| Check | v2 | v1 | Limit | Source (`scored.` unless noted) |
|---|---:|---:|---:|---|
| Full-model settled gain error | **0.043** | 0.505 | ≤ 0.10 | `model.settled_gain` |
| Full-model Markov-sum agreement, 256 / 512 | **0.040 / 0.043** | 0.472 / 0.504 | ≤ 0.10 | `model.agreement` |
| Full-model RMSE, final 52 / after 5 ms | 0.0082 / 0.0071 K | 0.097 / 0.084 K | ≤ 0.1 K | `model.rmse_*` |
| Model tail, 192 / 256 slots | 0.00089 / 0.00042 | 0.0076 / 0.0036 | < 0.10 | `model_decay.tail` |
| Reduced control: settled gain / final RMSE | 0.391 / 0.075 K | 3.54 / 0.68 K | must exceed 0.10 or 0.1 K | `control` |
| Measured evidence, absolute baseline, preamble | valid, pass, exact | same | | `measured_valid`, `absolute_pass`, `preamble_exact` (top level) |
| Cost (v1 units, reused) | 441 / 444 s, 1.55 GB | same | 1,800 s, 6 GiB | `cost_summary` (top level) |

- The gain error on the weakest column falls from 50% to 4.3%: v1's veto was a train-excitation gap, which the
  stimuli fill.
- The reduced control now fails on gain only (0.39 against 0.10); its final RMSE (0.075 K) is under the 0.1 K limit.
  The rule needs one failure, so the control holds, with a smaller margin than v1.

## Leave-one-out gain stability ([record/deck-freeze-v2.json](record/deck-freeze-v2.json), `loo`)

Max DC gain-vector change per direction when one source is left out:

| Left out | d0 | d1 | d2 | d3 | d4 |
|---|---:|---:|---:|---:|---:|
| One of 12 train programs (stimuli kept) | 0.0026 | 0.0052 | 0.037 | 0.022 | 0.012 |
| One of 6 stimulus units (reported only) | 0.0093 | 0.016 | 0.039 | 0.099 | 0.053 |

The fit no longer hinges on any single train program (v1's real-program LOO went up to 2.17, `excite-probe-v3.json`).

## Cost

Freeze 1.2 s, pilot receipt 0.09 s on the host (`wall_s` in each record). Stimulus solves: 6 units, 3,695 s, peak
1.95 GB ([record/stim-v1.json](record/stim-v1.json), `wall_s`, `peak_ram_bytes`).

## Next

Remaining four directions (d0-d3) on this freeze, then the full-deck score and floor v3.
