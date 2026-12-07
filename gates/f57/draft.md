# F57 draft: does G110's estimator ranking hold off ASAP7 (IHP SG13G2)?

Proposed 30 Nov 2026 (todo-gates F57; owner: "do all"). Not a realism test: the process node and predictive vs
foundry PDK change together. Builds on G75 (IHP sg13g2 Ibex power, kernels k0-k4), F46 (the sealed `g71_ihp` test
case set) and G110 (estimators, contrasts, the `cva6` unseen-design extension).

## Question

G110's estimators were fitted and ranked on ASAP7 power maps. When the CPU die's maps come from the same core built
on IHP SG13G2 (a real foundry PDK, 130 nm), do the ranking and the primary contrasts on the buried die hold?

## What exists (no new physical design needed)

| Item | Where |
|---|---|
| IHP Ibex tiled on G71, 5 kernels x 20 cases, test split only, tag `unseen-design-ihp`, sha256 faf64765... | `gates/f46/cases/v1/g71_ihp.npz` (built by `gates/f46/build_cases.py` with G109's recipe; parity checks there) |
| G110's seen-stack fits on G109's g71 train split and its unseen-design scorer | `gates/g110/run.py` (`_score_seen(..., return_fitted=True)`, `_score_cva6`) |

F46 used this case set only for conformal margins; G110's estimators have not been scored on it.

## Method (proposed)

Fit G110's full estimator set on G109's g71 train split (as G110), predict `g71_ihp` with `_score_cva6`'s path
(the unseen-design scorer, generalised to the tag), and compute on the buried die: summaries, contrast 1a
(ridge_map minus field_model, peak), 1b (ridge_map minus bayes_ref, pow_rel), 2 (3-seed MLP minus ridge_map,
peak), by paired group bootstrap over the 5 kernels (k4 is the sleep kernel: reported with and without it).

## Unseen data and dry run

The harness is deterministic, so a dry run on `g71_ihp` would be the gated run (L134). The dry run therefore scores
only G110's `cva6` tag through the generalised scorer (it must reproduce G110's recorded cva6 numbers: parity), and
measures cost; `g71_ihp` is scored once, in the gated run.

Dry run done 30 Nov (`dry/parity.py`, record `dry/parity.json`): G110's own `_score_cva6` is already generic in the
case set, so no scorer change is needed. Fitting on G109's g71 train split (content sha256 = G110's pin) and scoring
cva6 reproduces every summary number of all 11 estimators in G110's recorded cva6 extension (max abs diff 0.0). Cost:
fit 251 s, scoring under 1 s, 2.5 GB. `g71_ihp` (file sha256 c1d5f1e6...; 100 cases, groups ihp_k0-k4, test split
only) was not scored.

## Candidate decisions (for the bar-setters)

- Rank parity: ridge_map and field_model stay within G110's tie margin on peak error (or the ranking of the top 3 by
  peak error is unchanged).
- Power error budget on the buried die (pow_rel) for the best power estimator, against G110's cva6 extension.
- Groups: 5 kernels (4 active), so any bootstrap CI is wide; the bar-setters may prefer a sign-and-size bar over a
  CI bar.

## Prediction

The ranking holds (the estimators see the field through the same thermal stack; only the power pattern changes), and
the errors look like G110's cva6 extension: near the die average on power, small on temperature.

## Not claimed

Node and PDK effects are not separated; IHP maps are tiled and scaled to G71's budget (F46's recipe), so absolute
power is ASAP7-budget, not IHP's; 5 kernels, typical corner.
