# F77 draft (task f77-default-mismatch, RQ3 model mismatch): default-activity training on real-activity truth

Written 7 Dec 2026. Status: dry run on the cal split; the pass bar is the owner's, and no gated run happens before it.

## Question

RQ1 (G75) measured the default-activity shortcut: default switching overstates the 7 nm Ibex's power 3.02x and the
TPU's 1.63x, and flattens their maps. It never tested what that does to recovery. F77 asks: **do estimators fitted on
a default-activity benchmark recover buried-die temperature and power worse on real-activity chips?**

## The change

G84's pilot (`gates/g84/runs/main/host/cases.npz`, the same layouts as G72) with only its 240 train cases rebuilt;
cal and test cases stay G84's real-activity cases, readings keep G84's noise draws (`gates/f77/build.py`).

| Arm | Train power per case | Isolates |
|---|---|---|
| linear | G84 unchanged | reference |
| def_shape | the case's real block power, spread with the default map (G72 `ibex_def` coarsened to G84's 4 x 4 CPU regions; `tpu_def` resampled as G84 resamples the real TPU maps) | the flattened pattern, at real levels |
| def_full | default map at the default level: CPU block x 3.02 (G75), TPU block x tpu_def / tpu_W1 (G84's workload scaling); every train case identical | what a default-activity benchmark gives |

Fields are T_dark + Rb @ P_block, with Rb from F76's `build.response` on G84's factorised PACT operator. Two checks
run before scoring: one rebuilt case against a full solve (dry 1: 2.3e-13 and 5.5e-13 K), and G84's first train case
must decompose into the dark field plus Rb times its block power (added for dry 2).

## Dry run 1 (cal split, 80 cases, 4 programs; `record/dry_score_cal.json`)

Mean of per-program medians.

| Arm | Die | Field model RMSE (K) | Field model peak (K) | Bayes power error | Average-map RMSE (K) |
|---|---|---|---|---|---|
| linear | buried | 0.083 | 0.143 | 0.351 | 3.051 |
| def_shape | buried | 0.716 | 0.931 | 0.442 | 3.066 |
| def_full | buried | 26.088 | 56.912 | 2.183 | 26.088 |
| linear | top | 0.063 | 0.265 | 0.102 | 3.259 |
| def_shape | top | 1.122 | 1.985 | 0.216 | 3.340 |
| def_full | top | 23.129 | 53.686 | 0.972 | 23.129 |

- def_shape: the buried field-model RMSE rises 8.6x, the top 18x; buried power error rises 1.26x.
- def_full: with no variation between train cases, the field model returns the train mean (its numbers equal the
  average map's), at default power, so it is worse than the real average map by 8.5x.
- Noise floor: dry 2 redraws sensor noise 10 times (`dry/noise_floor.py`, `record/dry_noise_cal.json`). In F76 the
  field model's fit does not depend on train readings, so the floor comes from the scored readings only.

## Proposed bar (for the owner)

On the test split (G84's four test programs), mean of per-program medians, buried die:

1. **Primary (def_shape):** field-model RMSE def_shape / linear >= 2.0. Cal shows 8.6; 2.0 leaves room for the test
   programs to differ and is to be checked against dry 2's noise floor.
2. **Secondary (def_shape):** Bayes power error def_shape / linear >= 1.10 (cal 1.26).
3. **Descriptive (def_full):** reported, no bar; the collapse to the train mean follows from the design.

PASS = 1 and 2. Prediction: PASS.

## Validity (INVALID, not FAIL)

Either build check fails; the linear arm's test numbers differ from G84's record; any arm's train cases do not
differ from G84's while its cal/test cases differ.

## Design checks

- The variant is built on G84's operator and geometry, and parity with G84 is checked before scoring (above).
- The dry run scores cal only; the gated run scores test once.
- Imports by package (`gates.f76`), not bare module names.
- Arms set absolute block power, not a factor through G84's median normalisation.
- The noise floor uses the same mean-of-medians statistic as the bar.
- F77 reuses F76's `CASES`, `BLOCK`, response matrix and score summary across gate scripts; the shared
  parts move into `opentsense.bench` before the gate's commits.
- The gated run reads only G84's test rows; the dry run loads and validates them with the whole case set but scores cal rows only.

## Run plan

One run of `build.py <out> gates/f76/runs/dry/Rb.npy test`: factor about 212 s plus scoring, about 10 min,
2 GB. Registration committed first.
