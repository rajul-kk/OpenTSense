# F55: G110's cva6 unseen-design result with CACTI SRAM power (RQ3) — **FAIL** (valid)

- **Date:** 1 Dec 2026
- **Verdict:** **FAIL.** The buried-die (`bot`) peak-error bars break when cva6's eight `fakeram7` macros take
  CACTI-modelled power instead of fakeram's flat 3.09 mW each:
  - `field_model` fails on all five arms (0.27-0.40 K against a 0.2266 K bar);
  - `mlp_3seed` fails on three of five (0.27-0.40 K against 0.2394 K) and holds on itrs-hp x1 and itrs-lop.

  Everything else holds on every arm: `ridge_map`'s `bot` peak, the strong-over-weak ranking, both `top` parts and
  the power floor. Every validity check holds (`result.json` `valid: true`).
- **Registration:** [registration.md](registration.md) (queued `#543` before the single run, after the image files,
  dry code, pinned data and runner in `#523-#542`; sha256 `6f1f7753…`, equal to the hash the run recorded).
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `5060c247…`),
  [scores.json](record/gated/scores.json), [power.json](record/gated/power.json) (per window, per macro: counts,
  G75 and CACTI power), [units/](record/gated/units) (every arm's per-case metrics),
  [manifest.json](record/gated/manifest.json) (build file sha256s; the 36 MB builds stay local),
  [run.log](record/gated/run.log).
- **Run:** `OMP_NUM_THREADS=4 python gates/f55/run.py gates/f55/runs/main` (medium slot, 2 GB, 1 Dec 01:52-01:55,
  359 s), then `python gates/f55/evaluate.py gates/f55/runs/main`.

All numbers below come from `record/gated/result.json`, `scores.json` and `power.json`. The statistic is G110's: per
estimator, the mean over cva6's 3 test groups (kernels k0-k2, 60 cases) of each group's median peak error;
`mlp_3seed` is the mean of its three seeds' group medians. G110's fits are reused unchanged (no retraining).

## What was tested

G75 gives every `fakeram7` macro the same 3.09 mW whatever it does. F55 replaced the eight macro lines in each
kernel's power map with CACTI 7 numbers:
- access counts per macro from G75's own gate-level VCD windows;
- times CACTI's per-access energy, plus leakage, at 22 nm.

The 22 -> 7 nm factor is not settled, so five arms carry it: itrs-hp x1, x0.5 and x0.25, itrs-lstp x1 and itrs-lop
x1. Each arm's map is tiled as G109 tiles and rescaled to G75's tile total for its kernel. So only the map's shape
changes, not its total power. Each arm's 60 cases were then built through G109's unchanged builder and scored with
G110's fitted estimators.

| Window | G75 macros (8 x 3.09 mW) | CACTI itrs-hp x1 | itrs-lstp x1 | itrs-lop x1 |
|---|---|---|---|---|
| k0 | 24.70 mW | 5.96 mW (0.24x) | 3.95 mW (0.16x) | 5.67 mW (0.23x) |
| k1 | 24.69 mW | 5.45 mW (0.22x) | 3.38 mW (0.14x) | 5.33 mW (0.22x) |
| k2 | 24.71 mW | 5.98 mW (0.24x) | 3.96 mW (0.16x) | 5.67 mW (0.23x) |

The macros lose 76-86% of their power. Since each tile total is kept, that power moves to the logic around them.
The `bot` die's per-case peak rise spans 35.8-55.1 K in G75 and 37.1-57.1 K across the arms (`scores.json`
`builds`, lowest and highest case).

## 1. Validity (all hold)

| Check | Result |
|---|---|
| G75 arm rebuilt through F55's path equals G109's cva6 set (sha256 `68fe6151…`) and scores equal G110's cva6 record | yes; max difference 0.0 on summaries and every per-case array |
| Every reviewed input and the six build sha256s as pinned (`pins.json`, 95 inputs); versions and thread count as G110 | yes |
| Inputs unchanged start to end; evaluator, registration and pins as recorded | yes |
| CACTI: 12 runs ok; exactly the 8 macro lines replaced; plumbing; 999 counted edges, no X | yes |
| All six arms scored, each unit matching its pinned build; every per-case metric finite and >= 0; arm scores distinct | yes |

## 2. Decision (every bar on every CACTI arm)

Bars are the stricter of two independent checks' (registration, "Who fixed the bars"). G110's cva6 numbers clear all of
them: `bot` peak `field_model` 0.1266, `mlp_3seed` 0.1394, `ridge_map` 0.2849 K; `top` `mlp_3seed` 1.1224 K.

| Part | Bar | hp x1 | hp x0.5 | hp x0.25 | lstp x1 | lop x1 |
|---|---|---|---|---|---|---|
| `bot` peak `field_model` (K) | <= 0.2266 | **0.2721 no** | **0.3669 no** | **0.4017 no** | **0.3350 no** | **0.2870 no** |
| `bot` peak `mlp_3seed` (K) | <= 0.2394 | 0.2075 | **0.3317 no** | **0.3993 no** | **0.2746 no** | 0.2263 |
| `bot` peak `ridge_map` (K) | <= 0.50 | 0.3791 | 0.4529 | 0.4675 | 0.4172 | 0.3968 |
| `bot` ranking: best weak - worst strong (K) | >= 0.50 | 2.0006 | 1.9873 | 1.9818 | 2.0029 | 1.9950 |
| `top` peak `mlp_3seed` (K) | <= 1.50 | 0.4661 | 0.4439 | 0.4417 | 0.4387 | 0.4699 |
| `top` margin: min(field_model, ridge_map) - mlp (K) | >= 0.50 | 1.3511 | 1.4125 | 1.4358 | 1.3083 | 1.4089 |
| `bot` min power-estimator pow_rel | >= max(0.20, 0.70 x average) | 0.3094 (bar 0.2399) | 0.3027 (0.2274) | 0.3075 (0.2265) | 0.3001 (0.2279) | 0.3077 (0.2392) |

## 3. What it shows

- **The buried-die accuracy on cva6 is fakeram-sensitive.** With CACTI macro power, `field_model`'s `bot` peak
  error is 2.1-3.2x G110's (0.27-0.40 vs 0.127 K) and `mlp_3seed`'s 1.5-2.9x (0.21-0.40 vs 0.139 K). Both
  estimators still beat the weak ones by about 2 K, so the ranking survives; the absolute numbers do not.
- **The hard group is k1.** Its group medians are the largest on every arm, e.g. `field_model` 0.36-0.48 K against
  0.22-0.36 K on k0 and k2 (`result.json` `reported`). In G110 it was the easiest (0.083 K).
- **Smaller macro power, larger error.** Across the hp arms, scaling CACTI's energy and leakage down (x1 -> x0.25)
  raises `field_model` from 0.27 to 0.40 K and `mlp_3seed` from 0.21 to 0.40 K. The likely reason (not tested
  separately): the less power the macros hold, the further the map moves from the fakeram shape the estimators were
  fitted on.
- **The `top` die gets easier, not harder.** `mlp_3seed` 0.44-0.47 K against G110's 1.12 K; `field_model` and
  `ridge_map` 1.75-1.90 K against 3.72-3.74 K. The registration predicted the opposite ("buried-die bars likely
  hold; `top` most exposed"). Likely reason (not tested separately): fakeram's flat 3.09 mW macro spikes were what made `top` hard.
- **Power estimates hold.** The best power estimator's `bot` pow_rel stays at 0.30-0.31, above every floor. The
  average's pow_rel halves (0.67 -> 0.32-0.34), likely because the CACTI maps have no macro spikes.

## 4. Not claimed

- CACTI's 22 nm model with a swept scale stands in for ASAP7 SRAM silicon. The fakeram footprints and pin points are
  kept (no SRAM layout); FF corner as G75; cva6 only.
- G110's fits are not retrained on CACTI maps, so this measures transfer from fakeram-trained estimators. A retrained
  fit may close the gap; F55 does not test that.
- Each tile total is held at G75's, so the die's total power is unchanged and only its shape moves.

## 5. Dry checks and review

Ten dry records (`dry/runcheck-v1` ... `-v9`, `dry/runcheck`) and five re-checks before registration,
each listed with its fix in the registration's dry-check list. `dry/eval_synth.py` showed G110's own cva6 numbers
pass every bar and that each of 33 validity faults makes the verdict INCONCLUSIVE.

_Wording edit (9 Dec 2026, after the run): internal process notes removed from the registration and from comments in `evaluate.py`, `dry/eval_synth.py`. No code logic changed; the bytes the pins and records hold are in git history._
