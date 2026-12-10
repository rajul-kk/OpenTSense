# F65 draft: does a direct per-die power reading fix the buried power map?

Written 3 Dec 2026 (owner: "try the direct power measurement dry run"), before any F65 number is computed.

## Why

Buried-die power is not identifiable from temperature sensors (G54, G61b, B2, F62). A rail current sensor gives each
die's total power directly. Question: with that one number added, does the buried power **map** become usable, and do
the thermal sensors still add shape information beyond the total?

## Dry design

- Data: G71's bond family (F44 case sets, 8 tiers), train + cal only; buried power scales s 1 and 5 (F62's exact
  `scaled`). All sensors as built. 16 cells (tier, s).
- Estimators (all fitted on train, scored on cal):
  - `mean`: training-mean power map (the "guess" floor);
  - `bayes_ref`: as G110;
  - `scaled_mean`: training-mean buried shape scaled to the measured buried total (power reading only, no thermal);
  - `bayes_tot_<x>`: `bayes_ref` with one extra linear observation per metered die, `sum of die bins = total + noise`,
    noise sd x% of the die's train-mean total (x = 1, 5, 10; buried die only), plus `bayes_tot2_5` (both dies, 5%).
  - Total-reading noise drawn once per case (seed 165).
- Measured on the buried die: `pow_rel` (map error, relative), `total_rel`, `peak_err_K`; per cell the mean over cal
  programs of the program median (F62's aggregation).

## Kill rule (fixed before computing)

Direct power is worth a gate (new S2 cases, independent bars) only if both hold for buried `pow_rel` with `bayes_tot_5`:
1. below `mean` in >= 12 of 16 cells, and the median over cells at least 25% below `bayes_ref`;
2. at least 10% below `scaled_mean` in >= 12 of 16 cells (the thermal sensors add shape beyond the total).

If only 1 holds: the reading fixes the level, not the map; report, no gate.

## Predictions

The total reading cuts `total_rel` to about its noise. `pow_rel` drops 20-50% from `bayes_ref` and beats `mean` in
most cells. `scaled_mean` is nearly as good as `bayes_tot_5`, so rule 2 is the one at risk: the shape inside the
buried die is still blurred.

## Design checks

One population: cal split, buried die, the same cases for every arm; no test row read; per-cell
spread reported; rule 2 can fail: the power-only arm can match; noise drawn independently of the estimators.

## Dry result, cal split (3 Dec 2026; `dry/direct.py` -> `dry/out/direct.json`, 4 s)

Median over 16 cells, buried die: `pow_rel` mean 0.095, `bayes_ref` 0.075, `scaled_mean` 0.102, `bayes_tot_1`
0.065, `bayes_tot_5` 0.072, `bayes_tot_10` 0.074, both dies at 5% 0.071. All three rules fail. Cause found after the
run: the 4 cal programs' buried totals (1.45-1.49 W at s 1, r13) all sit within about 1% of the train mean (`mean`'s
`total_rel` 0.009), while train programs span 1.17-1.62 W. A 5% total reading has nothing to correct on this split.
(`peak_err_K` of the power-based arms is dominated by the binned operator's misfit, about 3.6-7 K; not read.)

## Amendment: leave one program out, and metering by quadrant (3 Dec 2026; written before computing)

Post hoc, so exploratory: the rule above stays failed. Same tiers, scales and arms, but scored leave-one-program-out
over all 16 train+cal programs (fit on 15, the held-out program's median, mean over the 16), so programs whose total
is far from the mean are included. One arm added: `bayes_quad_5`, the buried die split into 4 quadrant rail domains
(5x5 bins each), each metered at 5% of its train mean. The same three rule thresholds are reported on these rows.
Prediction: `bayes_tot_5` now beats `bayes_ref` by 10-30% (the low-total program dominates); `bayes_quad_5` gains a
little more; rule 2 still fails (the shape inside a domain stays blurred).

### Result (3 Dec 2026; `dry/direct.py` and `--lopo` -> `dry/out/direct.json`, `direct_lopo.json`; 4 s and 19 s)

The cal rows were rerun with the domain version of the script (noise redrawn): every median within 0.001 of the first run.

| Arm (buried `pow_rel`, median over 16 cells) | Cal split | Leave one program out | Gain vs `bayes_ref` (LOPO) |
|---|---|---|---|
| `mean` | 0.095 | 0.208 | -94% |
| `bayes_ref` (thermal only) | 0.075 | 0.108 | 0 |
| `scaled_mean` (die total 5%, no thermal) | 0.102 | 0.153 | -42% |
| `bayes_tot_10` / `_5` / `_1` (die total) | 0.074 / 0.071 / 0.064 | 0.106 / 0.102 / 0.089 | +0% / +2% / +10% |
| `bayes_tot2_5` (both dies' totals) | 0.070 | 0.100 | +3% |
| `scaled_quad_5` (4 quadrant totals, no thermal) | 0.066 | 0.103 | +4% |
| **`bayes_quad_5`** (thermal + 4 quadrant totals) | 0.065 | **0.081** | **+25%** (16/16 cells better; 3-56%) |

Rules on the LOPO rows: 1a holds (16/16 below `mean`); 1b fails (+2%, needs 25%); 2 fails (10 of 16 cells). On the
cal split all three fail. **F65 ends as a dry-stage negative for a per-die power reading.**

Why: the thermal sensors already fix the die total well (`bayes_ref`'s buried `total_rel` 0.027 LOPO): a die's total is
its smoothest mode, the one heat spreading keeps. A meter has to beat about 3% to add anything (1%: +10%). What is
missing is where the power is inside the die. Metering four quadrant domains gives that: +25%, more than either part
alone (thermal 0.108, quadrant totals alone 0.103, both 0.081). That arm was added post hoc on development data; it is
a lead for a registered claim, not a result.
