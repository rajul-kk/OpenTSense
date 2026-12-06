# F59 draft: backside power delivery on the benchmark's logic dies

Proposed 30 Nov 2026 (todo-gates F59). Builds on G60 (exploratory, not gated: backside power on one 3 x 3 mm die
needed well over 4x the sensors and had a 1.6 to 2.5x higher peak), G71 and G93's S2 stacks, G107 (sensor budget
on G71's buried die) and G110 (benchmark v2 estimators on G71 and S2).

## Question

Every benchmark stack keeps the logic die's bulk silicon (G71's buried CPU die 100 um, S2's base die 60 um), which
spreads heat sideways before it leaves. Backside power delivery (BSPDN) thins that silicon to under a micron and
puts the power network on the back. Do G110's estimator results and G107's sensor budget hold on the backside-power
version of the same stacks?

## Change (one stack transform, both stacks)

The logic die (G71 `bot`, S2 `base`) becomes, from the face toward its 3D partner outward:

| Layer | Thickness | k (W/m K) | Source |
|---|---|---|---|
| frontside BEOL (signal), S2 only (G71's stack has none) | G93's 10 um | G93's 2 | as G93 (ASSUMED there, swept 1-6) |
| device silicon, source in its top 0.5 um | 1 um | silicon | ASSUMED: imec-style BSPDN thins to about a micron |
| backside PDN (metal + dielectric, nano-TSVs folded in) | 3 um | 10, isotropic | ASSUMED, G60's value; reported at 3 and 30 |

The bulk silicon is removed: in a 3D stack the partner die is the carrier (no carrier wafer in the gated arm; a
50 um silicon carrier on a 1 um oxide bond between BEOL and partner is a reported arm). Everything else (powers,
cases, sensors, splits, solvers, package) is G84's / G110's. The die keeps its name, so every estimator, sensor
layout and score reads it unchanged.

Path, reusing what exists:
1. One transform in F59's own code (`variant.py`), applied to G71's yaml stack and to G93's `stacks.build` S2, not
   edits to G71's yaml or G93.
2. PACT conductance capture for each (G109's `capture_op.py` path; S2 about 10 s), checked against a full PACT
   solve and a 3D-ICE solve of G71 seed 0 (the plumbing check G84 runs for G71).
3. G84's `make_cases` with F59's solvers in place of G71's / S2's (`cases.py`, G84's file unchanged).
4. G110's `_score_seen` on each test split (the F50b path), and G107's `run.py` budget on the G71 variant.

## Controls

- The frontside arm through the same F59 code reproduces G110's pinned case-set sha256s (g71, s2) and G107's.
- Plumbing: the captured operator equals a full PACT solve of the variant to G84's tolerance.
- Can-fail: a reported check that the transform moved the field (peak rise on the logic die changes by more than
  the noise floor), so a pass is not a no-op.

## Candidate decisions (for the bar-setters)

- G110: do the primary contrasts' verdicts (holds / ties) on the logic die stay the same on both stacks? Does the
  best estimator's peak error stay within a stated budget?
- G107: is `bot2/uniform` still within 0.25 K of `bot8/uniform` (G107's bar (b))? G60 predicts not.

## Prediction

Higher and sharper peaks on the logic die (G60: 1.6 to 2.5x). G107's two-sensor budget fails; G110's ridge_map vs
field_model tie likely holds (both see the same physics through the response matrix), absolute errors rise.

## Not claimed

Effective isotropic layers (no anisotropic BEOL or PDN), thicknesses and k from published imec-style stacks stated
as assumptions, no electrical model of the PDN (IR is F60), and only the logic die changes.

## Dry run (30 Nov, `dry/`)

Change from the first plan (the table above now shows it): G71 has no BEOL layer, so its variant has none either (each stack keeps its own BEOL
rule; only S2's moves above the die when it turns frontside up). Device silicon 1 um (source 0.5 um: a die's source
must sit inside its thickness).

| Step | Result | File |
|---|---|---|
| PACT capture, g71 and s2 variants | seconds each (heavy slot, 2 GB) | `dry/op-*/meta.json`, `dry/capture*.log` |
| F59's solver vs the variant's own PACT solve | max 0.005 K, every die (PACT's output rounding) | `dry/cases.log` |
| 3D-ICE vs PACT, g71 variant, seed 0 | 0.43 K (bot) / 0.38 K (top) at an 88 / 72 K peak; frontside G71 0.07 / 0.23 K | `dry/ice_check.json` |
| Case sets v2-g71, v2-s2, v1-g71 | 270 s, 1.19 GB peak | `dry/cases/`, `dry/cases.log` |
| Scoring (G110 on v2 test splits; G107 budget chips 1-5) | 66 s g71, 21 s s2; budget minutes | `dry/score/`, `dry/score.log` |

Nominal rise on the logic die (seed 0 / nominal power), peak frontside -> BSPDN (`dry/compare_ref.py`):

| Arm | g71 bot | s2 base |
|---|---|---|
| gated (no carrier, k 10) | 50.5 -> 88.4 K (x1.75) | 40.7 -> 43.5 K (x1.07) |
| k_bspdn 3 / 30 | x1.76 / x1.73 | x1.07 / x1.07 |
| 50 um silicon carrier on 1 um oxide | x1.19 | x1.03 |

The carrier, not the PDN layer's k, sets the size of the effect: the bulk-free die has no silicon to spread heat.

G110's estimators on the logic die, frontside (G110's record) -> BSPDN, mean group median (`dry/score_g109cpu/`; the
first dry built v2 from G84's default CPU run, not G109's `g81b/runs/g109-ibex-tt`, and is superseded, L135):

| Stack | Estimator | peak error (K) | RMSE (K) | pow_rel |
|---|---|---|---|---|
| g71 bot | average | 4.50 -> 9.91 | 2.71 -> 3.22 | 0.172 -> 0.172 |
| | field_model | 0.13 -> 2.58 | 0.09 -> 0.60 | - |
| | bayes_ref | 2.08 -> 11.83 | 0.48 -> 2.65 | 0.088 -> 0.111 |
| | ridge_map | 0.14 -> 2.81 | 0.09 -> 0.62 | 0.080 -> 0.101 |
| s2 base | average | 2.94 -> 3.64 | 1.58 -> 1.85 | 0.177 -> 0.177 |
| | field_model | 0.41 -> 0.73 | 0.18 -> 0.27 | - |
| | bayes_ref | 0.61 -> 0.99 | 0.32 -> 0.70 | 0.040 -> 0.053 |
| | ridge_map | 0.39 -> 0.73 | 0.18 -> 0.27 | 0.037 -> 0.037 |

These are G110's test split: G110's harness is deterministic, so these are the numbers a gated G110 rescore would
give (L134; disclosed to the bar-setters).

G107's budget (v1, G84's own CPU run, so unaffected; case set identical in both dry runs), buried-die field RMSE minus `bot8/uniform`, independent offsets, chips 1-5: frontside dry (G107's
`dry/budget.json`) bot8 0.32 K, bot0 +0.06, bot2/uniform +0.05, bot2/greedy -0.01; BSPDN bot8 0.99 K, bot0 +0.05,
bot2/uniform +0.03, bot2/greedy -0.39, bot4/greedy -0.56, joint16/greedy -0.71 K. G107's relative bar (b) still
holds; the absolute error triples, and placement (greedy) recovers much of it, which uniform sensors do not.
