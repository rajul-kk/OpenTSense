# F52: G110's estimators, trained at TT, scored on SS and FF corner chips

**Verdict: PASS** (27 Nov 2026). With the estimators trained and calibrated on TT chips, test chips at the FF corner
(CPU die power x 1.304) raise the buried peak error by at most x 1.34 (S2 `ridge_map`), inside the x 1.5 bar; SS
chips lower it. The relative power error of `ridge_map` stays flat at FF and SS and rises at the slowed-clock SS.

- **Registration:** [registration.md](registration.md) (queued `#437` before the run; bars approved by the owner 27 Nov)
- **Draft and dry run:** [draft.md](draft.md); `dry/summary-v2.json`, `dry/slack-v2/`
- **Record:** [record/gated/result.json](record/gated/result.json.gz), [record/gated/manifest.json](record/gated/manifest.json)
- **Command:** `python gates/f52/run.py gates/f52/runs/gated`, one run
- **Cost:** 726 s wall (8 builds + 8 scoring units), 2.09 GB peak RSS (`result.json`)

## 1. Controls

| Check | Value | Pass |
|---|---|---|
| Pinned inputs (TT result, G110 record) | sha match (checked in-run) | yes |
| Train/cal T and P of every corner set identical to TT's | 6 of 6 | yes |
| TT test scores vs G110's record | max diff 5.0e-14 (tol 1e-6) | yes |

## 2. Registered bar: corner peak error <= 1.5 x TT peak error (test, primary die)

Mean over the 4 test groups of each group's median, peak error in K.

| Stack / die | Estimator | TT | FF (x1.304) | SS (x0.789) | SS_slow (x0.537) | Worst ratio | Met |
|---|---|---:|---:|---:|---:|---:|---|
| g71 / bot | ridge_map | 0.143 | 0.164 | 0.131 | 0.123 | 1.14 (FF) | yes |
| g71 / bot | field_model | 0.132 | 0.143 | 0.119 | 0.103 | 1.08 (FF) | yes |
| S2 / base | ridge_map | 0.388 | 0.521 | 0.301 | 0.204 | 1.34 (FF) | yes |
| S2 / base | field_model | 0.412 | 0.545 | 0.313 | 0.221 | 1.32 (FF) | yes |

## 3. Reported, not gated: relative power error

| Stack | Estimator | TT | FF | SS | SS_slow |
|---|---|---:|---:|---:|---:|
| g71 | ridge_map | 0.080 | 0.076 | 0.086 | 0.103 |
| g71 | bayes_ref | 0.088 | 0.092 | 0.096 | 0.155 |
| g71 | average | 0.172 | 0.302 | 0.296 | 0.810 |
| S2 | ridge_map | 0.037 | 0.037 | 0.038 | 0.041 |
| S2 | bayes_ref | 0.040 | 0.042 | 0.041 | 0.045 |
| S2 | average | 0.177 | 0.317 | 0.284 | 0.799 |

Reading: the readings-driven estimators follow a uniform corner scale (their power error barely moves), while the
workload-blind `average`, which carries TT's power level, is off by the corner factor itself (0.80 at SS_slow). The
error in K moves with the temperature rise: up at FF, down at SS. The dry run predicted FF as the likeliest
failure; it was the worst case, but within the bar.

## 4. What this means

A uniform process corner on the CPU die (the dry run showed its map shape does not change, cosine 0.99999) does not
break TT-trained estimators that read the sensors: the error grows roughly with the power at FF and the relative
power error holds. Caveats: global corners only (no within-die variation, no RC corners); the corner is applied to
the CPU block only; SS at the TT clock is non-physical (SS misses timing by 658 ps), and SS_slow models the slowed
clock as a power scale only (a 1.47x longer run is not modelled in the case windows); 4 test groups.

Design checks: inputs pinned by hash, one population per comparison with train-only fits, bit-identical rebuilds,
resumable units with end markers, every number above is from `record/gated/result.json` or the cited dry files,
gated-only inputs checked before the run, corner applied to the scored rows so the train normaliser stays at TT, no
operating point chosen after scoring.
