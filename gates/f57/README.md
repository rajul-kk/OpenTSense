# F57: G110's estimator ranking on IHP SG13G2 CPU maps (RQ2) — **FAIL** (valid)

- **Date:** 30 Nov 2026
- **Verdict:** **FAIL**. Four of the eight registered parts miss on the four active IHP kernels: 1a, 1b, 2, and
  ridge_map's peak budget. field_model transfers (0.122 K peak error, below its G110 value of 0.132 K). ridge_map does
  not (0.344 K, 2.4x its G110 value of 0.143 K). Every validity check holds (`result.json` `valid: true`).
- **Registration:** [registration.md](registration.md) (queued `#505` before the single run; sha256 `2fc075b6…`,
  equal to the hash the run recorded).
- **Record:** [record/gated/result.json](record/gated/result.json), [scores.json](record/gated/scores.json.gz),
  [per_case.npz](record/gated/per_case.npz), [manifest.json](record/gated/manifest.json),
  [run.log](record/gated/run.log).
- **Run:** `python gates/f57/run.py gates/f57/runs/main` (medium slot, `OMP_NUM_THREADS=4`, 253 s), then
  `python gates/f57/evaluate.py gates/f57/runs/main`.

All numbers below come from `record/gated/result.json`. The statistic is the mean over kernels of the kernel median
on the buried die `bot`, gated on ihp_k0-k3 (80 cases). CIs are G110's paired group bootstrap (10,000, seed 0), reported
only.

## What was tested

G110 fitted its 11 estimators on G109's g71 train split (ASAP7 power maps) and ranked them. F57 keeps those fits and
scores F46's sealed `g71_ihp` case set. In that set the buried CPU die's maps come from the same Ibex built on IHP
SG13G2 (G75), tiled and scaled to G71's budget. Node (130 nm vs 7 nm) and PDK kind change together, so this is a
transfer test, not a realism test.

## 1. Validity (all hold)

| Check | Result |
|---|---|
| Case-set content sha256: g71 and cva6 equal G110's pins, g71_ihp equals F46's (faf64765…) | yes |
| Fits on the 240 g71 train cases only | yes |
| In-run parity: G110's cva6 extension reproduced (all 11 estimators and `mlp_3seed`, identical keys) | max difference 0.0 |
| Schema: 100 cases, 20 per kernel, test split, tag `unseen-design-ihp`, dies [top, bot], noise 0.1 K, G109's sensors | yes |
| Per-case metrics finite; smallest active buried-die power norm above the 1e-30 clamp | yes (0.284) |
| Sanity: ridge_map_a10000 - ridge_map peak >= 0.0573 K, CI > 0 | +1.937 K [1.216, 2.518] |
| Sanity: field_model - average peak < 0, CI < 0 | -3.102 K [-3.909, -2.228] |
| Not coincident: median abs(ridge_map - field_model) predicted peak > 0.01 K | 0.273 K |
| Inputs unchanged start to end; evaluator, registration and G110's runner equal the recorded hashes | yes |

## 2. Decision (active kernels ihp_k0-k3)

| Part | Bar | Value | 95% CI | Pass? |
|---|---|---|---|---|
| 1a abs(ridge_map - field_model) peak | < 0.0311 K | +0.221 K | [0.195, 0.248] | no |
| 1b ridge_map - bayes_ref pow_rel | <= -0.00167 | +0.0138 | [0.0136, 0.0142] | no (sign reversed) |
| 2 abs(mlp_3seed - ridge_map) peak | < 0.1106 K | -0.195 K | [-0.224, -0.170] | no |
| Top-3 by peak = {field_model, ridge_map, mlp_3seed} | set equal, no tie at third | field_model, mlp_3seed, ridge_map | | yes |
| field_model peak | <= 0.30 K | 0.122 K | | yes |
| ridge_map peak | <= 0.30 K | 0.344 K | | no |
| ridge_map pow_rel | <= 0.65 | 0.364 | | yes |
| ridge_map pow_rel below average's | < 0 | -0.117 (0.364 vs 0.481) | | yes |

G110-style verdicts (reported): 1a, 1b and 2 all "holds", meaning the differences are real, not ties. In G110 1a and 2
tied on g71.

## 3. Peak error per estimator (active kernels, K)

| Estimator | F57 (IHP) | G110 g71 test (ASAP7) |
|---|---|---|
| field_model | 0.122 | 0.132 |
| mlp_3seed | 0.148 | 0.150 |
| ridge_map | 0.344 | 0.143 |
| bayes_lw | 0.758 | 0.676 |
| bayes_power | 0.771 | 0.702 |
| bayes_ref | 2.278 | 2.080 |
| ridge_map_a10000 | 2.281 | 3.167 |
| average | 3.224 | 4.499 |

G110's column is from `gates/g110/record/gated/result.json` (`primary.g71_ideal`, die `bot`).

## 4. Reported, not gated

| Slice | 1a | 1b | 2 | field_model / ridge_map / mlp_3seed peak (K) |
|---|---|---|---|---|
| All five kernels | +0.208 | +0.0077 [-0.0047, 0.0141] | -0.135 | 0.128 / 0.336 / 0.201 |
| ihp_k4 alone (sleep kernel) | | | | 0.150 / 0.303 / 0.412 |

## What it means

On IHP-built CPU maps, the physics-based field_model and the three-seed MLP keep G110's accuracy. ridge_map's learned
power-to-temperature map loses it: its peak error rises 2.4x, and it falls behind bayes_ref on power error. The dry
run showed the same on G110's other unseen design, cva6 (1a +0.158 K, 2 -0.146 K; `registration.md`). ridge_map's
G110 ranking therefore holds only for CPU patterns like its training set's. Whether the cause is the node or the PDK
is not separated.

**Not claimed:** node and PDK effects separately; IHP's absolute power (maps tiled and scaled to G71's budget); other
corners than TT; stacks other than g71.
