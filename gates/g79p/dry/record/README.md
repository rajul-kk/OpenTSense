# G79p dry run v1: APOLLO-style regional meter on train and cal (test sealed)

Design: [../../draft.md](../../draft.md). Report only, no bar. Sources: [fit-v1.json](fit-v1.json) (every fit,
baseline and control number below) and [extract-v1-manifest.json](extract-v1-manifest.json) (extraction).
Commands: `gates/g79p/extract.py --out gates/g79p/dry/extract-v1` (train, cal), then
`gates/g79p/dry/fit.py gates/g79p/dry/extract-v1 gates/g79p/dry/record/fit-v1.json`, each under a slot on the host.

## Data

- 339 windows of 1,000 cycles: train 259 (12 programs, idle has 39), cal 80 (4 programs). Test programs were never
  opened. 0 failed windows, 0 x/z value changes (`programs.*.total_xz_changes`).
- Labels: per-instance OpenSTA power summed into G81b's 4 × 4 regions; every window's placed sum matches the
  report's Total within 1.42e-6 relative (`max_total_rel_diff`), and every program's region shares equal G81b's
  recorded shares (`g81b_region_share_match`).
- Candidates: 36,427 one-bit `tb.dut` signals, 17,834 distinct and varying on train (`candidates`).
- Cost: extraction 971 s, peak 122 MB (`wall_s`, `peak_rss_bytes`); fit 2,550 s (`wall_s`).

## Results (region RMSE in mW, relative to mean region power)

| Model | Train, leave one program out | Cal (fit on all train) |
|---|---|---|
| B0 constant (train mean) | 0.102 (22.8%) | 0.027 (5.8%) |
| B1 regional toggle counters (G81b's 16 sums, per-region line) | **0.061 (13.6%)** | **0.018 (3.9%)** |
| B2 total toggles, train-mean shares | 0.075 (16.8%) | 0.031 (6.9%) |
| Meter N = 8 | 0.078 (17.5%) | 0.058 (12.8%) |
| Meter N = 16 | 0.072 (16.1%) | 0.029 (6.3%) |
| Meter N = 32 (chosen by LOPO) | 0.066 (14.8%) | 0.019 (4.2%) |
| Meter N = 64 | 0.070 (15.8%) | 0.024 (5.4%) |

- **The meter does not beat the regional toggle counters.** On train LOPO every meter size is worse than B1. On cal,
  N = 32 against B1, paired per window: +0.0006 mW (sd 0.0071, 80 windows; `cal_paired_meter_minus_B1`). Per program
  the sign changes (slre −0.0078, depthconv +0.0004, wikisort +0.0032, xgboost +0.0065 mW).
- **Quantisation.** 8-bit weights raise the cal error from 0.019-0.029 mW (float) to 0.032-0.054 mW at N = 16 to
  64 (N = 32: 0.019 → 0.054); 4-bit weights fail
  (0.35-0.71 mW, worse than the constant). The weights act on raw counts with one scale per region, so a few large
  weights set the step; a per-signal scale or a centred input would be the next try.
- **Selection is unstable.** Mean Jaccard overlap of the selected sets across the 12 LOPO folds is 0.38-0.45.
- **Generalisation to a held-out regime is poor.** Fitted without idle and scored on idle (`control_C2_idle_shift`),
  the N = 32 meter's region error is 0.165 mW (48%), against 0.019 mW on cal.
- Totals: the N = 32 meter's die-total error on cal is 0.150 mW (2.1%), B1's 0.117 mW (1.6%).

## Controls

| Control | Region RMSE (mW) | Reading |
|---|---|---|
| C1: inputs from another cal program (cyclic) | 0.032 | worse than the aligned meter (0.019) and than the constant (0.027): the meter uses window-specific inputs |
| C2: idle held out, inputs shifted one window | 0.222 against 0.165 aligned | shifting hurts, so idle phase changes are tracked, though coarsely |

## Cal error model for G79 (Amendment 3, arm 3)

N = 32, float weights, 80 cal windows (`cal_error_model`): per-region bias −0.008 to +0.026 mW, sd 0.001-0.031 mW,
relative sd median 2.2% (range 0.5-19.9%); residual correlation across regions median 0.23 (−0.70 to 0.87). This
is the observation model G79's imported-meter arm would use. Since the meter is no better than B1, the B1 error
model would serve equally; that choice is left to the owner with the bars.

## Limits

- 20 windows per program from near-flat programs: the cal error is mostly within-program spread, which is small
  (B0 is already 5.8% on cal). The LOPO numbers are the harder test.
- Labels are OpenSTA window averages; there is no per-cycle truth, so the meter cannot be tested at APOLLO's
  per-cycle resolution here.
- Selection uses the multi-task Lasso (shared support), not APOLLO's MCP (draft deviation).

## Open for the owner

Whether G79p goes to registration at all, given that the regional counters already match the meter. If yes: the bar
(e.g. LOPO region error below B1's by a margin with a paired test) and N / bit width. Either way, G79's regional arm
can use the measured cal error model above.
