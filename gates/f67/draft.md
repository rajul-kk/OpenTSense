# F67 draft: a sparse hotspot power model for the buried die, with rail-domain meters

Written 3 Dec 2026 (owner: "F67"), before any F67 number is computed.

## Why

F66: on moving hotspots the linear-Gaussian power prior (learned from fixed-floorplan programs) is the limit; meters
alone (0.594) beat thermal + meters (0.725 with misfit-aware noise). A concentrated hotspot is sparse: one blob plus a
background. Fitting the blob's position directly may let the thermal sensors place it inside the metered domain.

## Model

Buried die bins p_b = a * mu_b + h * blob_j, a, h >= 0, with mu_b the train-mean buried map and blob_j a block of
1x1, 1x2, 2x1 or 2x2 bins at position j (all positions: 361 candidates). Top die marginalised with its Gaussian prior:
readings noise covariance = H_t C_t H_t^T + diag(noise^2 + misfit variance) (F66's misfit-aware noise), readings
referenced as `bayes_ref` (target y - y0 + H_b mu_b). Meter rows (if any): S p_b = measured domain totals, sd 5% of
the domain's train mean. Per candidate, non-negative weighted least squares for (a, h); the candidate with the least
weighted residual wins.

## Dry design (development data, as F66)

- A: F44 bond family, leave one program out (16 cells). B: fit on G109 g71 train+cal, score on F46's `g71_hotspot`
  (spent test split, development here), unseen zones; and leave one zone out.
- Arms: `sparse` (thermal only), `sparse_dom_4` (thermal + 4 quadrant meters); comparators from F66, same noise draws:
  `bayes_ref_m`, `bayes_dom_4_m`, `scaled_dom_4` (meters alone).
- Measured: buried `pow_rel` and peak-bin hit (within one bin), aggregated as F66.

## Kill rule for registration (fixed before computing)

Advance only if all hold:
1. B unseen zones: `sparse_dom_4` at least 10% below `scaled_dom_4` (thermal adds to meters on moving hotspots);
2. B unseen zones: `sparse_dom_4` at least 25% below `bayes_dom_4_m`;
3. A: `sparse_dom_4` no more than 10% above `bayes_dom_4_m` (it does not break normal programs).

## Predictions

B: `sparse_dom_4` about 0.4-0.5 (beats meters alone by 15-30%), peak-bin hit near 1. A: worse than `bayes_dom_4_m`
(G71's maps are not one blob), likely failing rule 3 by 10-40%; if so a selector (blob vs Gaussian by residual) is
the next question, not part of this rule.

## Design checks

Same cases, noise draws and meters for every arm; no G109 test row; F46 spent split disclosed;
candidate set fixed geometrically; each rule can fail: meters alone and the Gaussian arm are both strong;
per-cell / per-zone spread in the output.

## Dry result (3 Dec 2026; `dry/sparse.py` -> `dry/out/sparse.json`)

| Buried `pow_rel` (peak bin within 1 bin) | A: bond family | B: unseen zones | B: leave one zone out |
|---|---|---|---|
| `bayes_ref_m` | 0.115 (0.99) | 1.060 (0.74) | 0.885 (0.96) |
| `bayes_dom_4_m` | **0.079** (0.99) | 0.725 (1.00) | 0.902 (1.00) |
| `scaled_dom_4` (meters alone) | 0.102 (0.99) | **0.594** (1.00) | **0.614** (1.00) |
| `sparse` | 0.222 (0.97) | 1.464 (0.68) | 0.888 (0.84) |
| `sparse_dom_4` | 0.165 (0.99) | 1.075 (0.79) | 0.703 (0.97) |

All three rules fail (B: 1.075 vs meters alone 0.594 and `bayes_dom_4_m` 0.725; A: 1.99x `bayes_dom_4_m`).
**F67 ends as a dry-stage negative.** Prediction wrong on B.

Diagnosis (after the run, `scratchpad` oracle check): with the true map, the best blob in the candidate set gives
`pow_rel` 0.302 (median over the 160 hotspot cases; the scaled mean alone 0.857), so the model can represent these
hotspots. The thermal fit picks the wrong blob: the readings are dominated by the binned operator's case-varying misfit
and the top die's own moving hotspot (top misfit RMS 2.97 K, against a G71-trained top prior), so the residual that
ranks candidates does not point at the buried hotspot.
