# G79 step deck v2, full: pass (23 Nov 2026)

All six units (ref, d0-d4) on the v2 freeze ([deck-pilot-v2.md](deck-pilot-v2.md)). ref and d4 are v1's, adopted by
sha256; d0-d3 were solved on 23 Nov in the pinned G94 image. Source for every number:
[record/deck-full-v2.json](record/deck-full-v2.json) (`pass: true`, `deck_pass`, `control_fails`, `absolute_pass`,
`train_rmse_pass` all true).

## Four-mode plant against the measured steps (`scored.model`)

| | d0 | d1 | d2 | d3 | d4 | Pooled | Limit |
|---|---:|---:|---:|---:|---:|---:|---:|
| Settled gain error | 0.007 | 0.039 | 0.005 | 0.023 | 0.043 | 0.010 | ≤ 0.10 |
| Markov-sum agreement, 512 | 0.006 | 0.039 | 0.005 | 0.023 | 0.043 | | ≤ 0.10 |
| RMSE final 52 slots (K) | 0.0067 | 0.0197 | 0.0009 | 0.0033 | 0.0082 | 0.0101 | ≤ 0.1 |
| RMSE after 5 ms (K) | 0.0076 | 0.0170 | 0.0014 | 0.0030 | 0.0071 | 0.0090 | ≤ 0.1 |

- Train full-workload RMSE on the 12 real programs: 0.0345 K, against v1's 0.0338 K (`train_rmse`, limit 0.1 K);
  the stimuli fix the step gains without degrading the train fit.
- Impulse tail at 192 slots is largest in d0 (0.025 model, 0.028 measured system; `scored.model_decay`,
  `scored.system`), still under the 0.10 limit.

## Reduced control (`scored.control`, must fail gain or final RMSE)

| | d0 | d1 | d2 | d3 | d4 | Pooled |
|---|---:|---:|---:|---:|---:|---:|
| Settled gain error | 0.200 | 0.186 | **0.090** | 0.335 | 0.391 | 0.201 |
| RMSE final 52 (K) | 0.234 | 0.095 | **0.016** | 0.049 | 0.075 | 0.120 |

The control fails pooled and in four directions. **In d2 it passes both limits** (0.090 against 0.10, 0.016 K
against 0.1 K): along d2 the slow tau1 mode adds nothing the three-mode bank lacks. The deck rule is pooled
(`control_fails: true`); d2's per-direction result is a near-miss to carry into floor v3's reading.

## Residual diagnostics (L87; reported, `vetoes_adequacy: false`)

6,002 of 8,000 computable autocorrelation and input-correlation tests exceed the 99% Bonferroni band
(`residual_diagnostics.total_exceedances`, `computable_M`). The residuals are small (RMSE ≤ 0.02 K) but strongly
structured: they are deterministic model error on noise-free step traces, not white noise, so the bands built for
white residuals are exceeded almost everywhere. This is recorded, not scored.

## Validity and cost

Absolute baseline: handoff 0.0 K, after 0.017 K (limit 0.05 K, `absolute`); preambles exact in every unit
(`preamble_exact_by_unit`). Units 416-444 s, peak 1.54-1.61 GB (`cost_summary.units`). Scoring 0.7 s on the host.

## Next

Floor v3 on this frozen plant (G79 dry step: retuned Kalman tau and quasi-static sigma, paired floor draws).
