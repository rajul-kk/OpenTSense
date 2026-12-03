# F44 (G85): Die Coupling and Bond Resistance (RQ3) — **PASS**

- **Date:** 25 Nov 2026
- **Verdict:** **PASS**. `complete: true`, all inputs finite, all 9 pinned CaseSet SHAs and both dry-record SHAs
  verified. Primary, Trend and Control 2 hold. No thin-twin confound flag.
- **Registration:** [registration.md](registration.md) (queued `#408`, runner `#409`, before the single sealed run).
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `0338ae5a…`),
  [record/gated/run.log](record/gated/run.log).
- **Run:** `python -u -W error gates/f44/run.py gates/f44/runs/gated`, heavy slot, `OMP_NUM_THREADS=4`, `rc=0`.
  9 units, 44–49 s each (`run.log`), about 7 min in total. Peak RAM was not sampled (slot 3 GB).

All numbers below come from `record/gated/result.json`. The die is `bot` (buried) and the metric is buried `pow_rel`
unless stated otherwise. Each statistic is the mean over the 4 test programs of the per-program median; CIs are 95%
group-bootstrap intervals (10,000 resamples).

## 1. Bars

| Bar | Rule (registration §4) | Result | Holds |
| --- | --- | --- | --- |
| Primary, `bayes_ref` | `r0p3 − r13`: CI lower bound > 0 and diff ≥ 0.008023 | +0.1050 [+0.0824, +0.1359] | yes |
| Primary, `ridge_map` | `r0p3 − r13`: CI lower bound > 0 and diff ≥ 0.014075 | +0.0352 [+0.0186, +0.0550] | yes |
| Trend | Spearman vs R'' over the 6 thick tiers ≤ −0.8, both estimators | −1.0 (`bayes_ref`), −1.0 (`ridge_map`) | yes |
| Control 2 | `ridge_map` buried peak: `r13_nobur8` > 0.30 K and `r13` < 0.25 K | 0.3648 K vs 0.1434 K | yes |

Buried `pow_rel` per tier (`score_pow_rel`):

| Tier | R'' (mm²K/W) | `bayes_ref` | `ridge_map` |
| --- | ---: | ---: | ---: |
| `r13` | 13.33 | 0.0878 | 0.0804 |
| `r10` | 10 | 0.0918 | 0.0826 |
| `r5` | 5 | 0.1009 | 0.0880 |
| `r2p5` | 2.5 | 0.1090 | 0.0941 |
| `r1p2` | 1.2 | 0.1284 | 0.1019 |
| `r0p3` | 0.3 | 0.1928 | 0.1156 |

A thinner bond couples the dies more tightly and makes buried power harder to recover, as predicted before the run.
From `r13` to `r0p3`, `bayes_ref`'s buried power error rises 2.2× and `ridge_map`'s 1.4×, and both rise at every
step.

## 2. Thin-twin control (flag, not a bar)

| Pair | Estimator | diff | 95% CI | 3 × pair floor | Flag |
| --- | --- | ---: | --- | ---: | --- |
| `r1p2 − r1p2_thin` | `bayes_ref` | +0.000088 | [−0.000053, +0.000234] | 0.000229 | no |
| `r1p2 − r1p2_thin` | `ridge_map` | +0.000117 | [+0.000030, +0.000223] | 0.000683 | no |
| `r0p3 − r0p3_thin` | `bayes_ref` | +0.000259 | [−0.001139, +0.001656] | 0.000491 | no |
| `r0p3 − r0p3_thin` | `ridge_map` | +0.000276 | [−0.000599, +0.001114] | 0.000909 | no |

At the two tested tiers, cutting the bond 10× thinner (20 → 2 µm, same R'') shifts buried `pow_rel` by at most
0.00028, under 0.8% of the primary rise (CI upper bounds at most 3.2%), and within three pair floors. So lateral
spreading in the 20 µm layer does not drive the buried-power R'' effect, and the effect is not restated as an upper
bound. Limits: only `r1p2` and `r0p3` have twins, and a 2 µm isotropic layer still conducts sideways. On the
reported buried *peak*, `bayes_ref` does move between `r0p3` and `r0p3_thin` (2.550 vs 2.687 K, 29% of its
`r0p3 − r13` shift), so this conclusion is for power only.

## 3. Dry predictions vs the sealed run

| Prediction (registration §4, train CV) | Sealed test | Matched |
| --- | --- | --- |
| Primary holds: `bayes_ref` +0.1235, `ridge_map` +0.0725 | +0.1050, +0.0352 | yes (both smaller on test) |
| Trend −1.0 for both | −1.0 for both | yes |
| Control 2: 0.543 K vs 0.184 K | 0.365 K vs 0.143 K | yes |
| Thin flag on `r0p3 − r0p3_thin` for `bayes_ref` (+0.00179 > 0.000491) | +0.000259, no flag | **no** (dry flag not seen on test) |
| No thin flag elsewhere | no flag | yes |

## 4. Cross-check against G110 (A15)

`r13` is G109's gated g71 set and `r13_nobur8` is G109's `g71_nobur8` variant, so their test scores must equal G110's
sealed run on the same sets. They match to every printed digit (`gates/g110/record/gated/result.json`, `primary.g71_ideal`
and `variants.g71_nobur8`, `bot`, `all`):
- `ridge_map` peak: 0.14338994664045313 K;
- `ridge_map` `pow_rel`: 0.08037483807614215;
- `bayes_ref` `pow_rel`: 0.08778030279236014;
- `g71_nobur8` `ridge_map` peak: 0.36479197621924175 K.

## 5. Reported, not gated

Buried peak error and buried power error per tier (`reported_scores`):

| Tier | `ridge_map` peak (K) | `field_model` peak (K) | `bayes_ref` peak (K) | `bayes_power` `pow_rel` | buried DFS |
| --- | ---: | ---: | ---: | ---: | ---: |
| `r13` | 0.143 | 0.132 | 2.080 | 0.370 | 2.601 |
| `r10` | 0.150 | 0.139 | 2.191 | 0.391 | 2.518 |
| `r5` | 0.145 | 0.129 | 2.418 | 0.437 | 2.364 |
| `r2p5` | 0.139 | 0.117 | 2.552 | 0.520 | 2.245 |
| `r1p2` | 0.125 | 0.117 | 2.592 | 0.747 | 2.097 |
| `r0p3` | 0.085 | 0.082 | 2.550 | 1.375 | 1.813 |
| `r13_nobur8` | 0.365 | 0.348 | 2.541 | 0.679 | — |

- **Buried peak:** the field estimators' buried peak error falls as the bond thins (`ridge_map` 0.143 → 0.085 K).
  `bayes_ref`'s rises (2.08 → 2.55 K). Stronger coupling helps the estimators that map temperature directly and hurts
  the binned power-inversion path.
- **Secondary G110 ranking:** `ridge_map` and `field_model` stay within 0.023 K of each other (largest gap 0.0222 K, `r2p5`) on buried peak at every
  tier. `ridge_map` has the lower buried `pow_rel` than `bayes_ref` at every tier. Both are the G110 pattern, and
  both are reported only.
- **DFS (owner decision 4):** buried DFS falls monotonically with R'' (2.60 → 1.81), alongside the rising power
  error. This is not an independent test: both are monotone in R'' (registration §4).
- **`bayes_power` without buried sensors** has a 7.56 K buried peak error at `r13`, worse than `average`'s 4.50 K. The
  same pattern was seen in the dry run and is still not diagnosed.

## 6. Caveats

- Only 4 test programs: a CI above 0 means all or nearly all of them move the same way, not a population estimate.
- The floors cover fold assignment only (owner decision 3). The binding check is the CI.
- One stack (G71), one solver (PACT), isotropic bond layers; no claim about real bond technologies beyond R''.
- The effects on test are smaller than in dry CV (`ridge_map` primary +0.035 vs +0.072). The test programs differ
  from the train programs, and with 4 groups the difference is not tested.
