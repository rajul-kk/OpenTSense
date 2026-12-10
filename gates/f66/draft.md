# F66 draft: rail-domain power meters for the buried power map, including moving hotspots

Written 3 Dec 2026 (owner chose "1": a registered gate for region metering with a moving-hotspot case set), before any
F66 number is computed.

## Why

F65: a per-die power reading adds almost nothing (thermal sensors already fix the die total), but 4 quadrant meters
cut buried `pow_rel` by 25% (post hoc, development data). G69 / G81c / F46: estimators trained on a fixed floorplan
fail when the hotspot moves. A domain meter reports where the power went, so it may help most exactly there.

## Claim (to be registered after the dry and independent bars)

On G71, `bayes_ref` plus K rail-domain power readings on the buried die (each the domain's total + noise, sd 5% of its
train mean) recovers the buried power map better than `bayes_ref` alone and better than the meters alone, on held-out
programs and on moving-hotspot cases in zones never seen in training.

## Dry design (development data only)

- **A, bond family:** F44 case sets (8 tiers, scales 1 and 5, train+cal), leave one program out over the 16 programs,
  as F65.
- **B, moving hotspots:** fit on G109 g71 train+cal (fixed floorplan); score on F46's `g71_hotspot` cases (8 zones x 20
  cases; same grid, operator and sensors as G109 g71, checked). That split was F46's spent test set, so here it is
  development data; the gated run needs a fresh draw of the same generator (new seed). Also **B-lozo**: training adds
  the other 7 zones (leave one zone out), to see whether calibration across spatial patterns closes the gap with or
  without meters.
- Arms: `bayes_ref`; `bayes_dom_K` (thermal + K meters), K = 1, 4, 25 (blocks of 10x10, 5x5, 2x2 bins); `scaled_dom_K`
  (meters alone: train-mean shape scaled per domain).
- Measured on the buried die: `pow_rel`, and the power hotspot: share of cases whose estimated peak bin is within one
  bin of the true peak bin. A: mean over held-out programs of the program median; B: mean over zones of the zone median.

## Kill rule for going to registration (fixed before computing)

Advance only if, for K = 4, both hold:
1. `bayes_dom_4` buried `pow_rel` at least 15% below `bayes_ref` (median over A's 16 cells) and at least 25% below on B;
2. `bayes_dom_4` at least 10% below `scaled_dom_4` on A and on B (the thermal sensors still add).

## Predictions

A: about +25% for K 4 (F65), +35-50% for K 25. B: `bayes_ref` is poor (concentrated hotspots lie outside the G71
prior) and K 4 gains more than on A (+30-50%); `scaled_dom_4` cannot place a hotspot inside its quadrant, so rule 2
holds on B. B-lozo shrinks `bayes_ref`'s error (G69's lesson) but leaves a gap that meters close.

## Design checks

Same cases and noise draws for every arm; G109 test rows not read; F46's spent test split disclosed as
development; per-cell and per-zone spread reported; rule 2 can fail; domains fixed geometrically,
not chosen from the data.

## Dry result (3 Dec 2026; `dry/domains.py` -> `dry/out/domains.json`)

| Buried `pow_rel` (peak bin within 1 bin) | A: bond family LOPO | B: unseen zones | B: leave one zone out |
|---|---|---|---|
| `bayes_ref` | 0.108 (0.99) | 1.330 (0.74) | 0.957 (1.00) |
| `bayes_dom_1` / `scaled_dom_1` | 0.103 / 0.156 | 1.302 / 0.873 | 0.972 / 0.891 |
| `bayes_dom_4` / `scaled_dom_4` | **0.082** / 0.102 | 0.923 (0.90) / **0.594** (1.00) | 1.020 / **0.614** |
| `bayes_dom_25` / `scaled_dom_25` | **0.070** / 0.113 | 0.846 / 0.738 | 1.036 / 0.774 |

Rules: 1 holds (A +23.5%, B +30.6%); 2 holds on A (dom_4 20% below scaled) but **fails on B**: meters alone beat
thermal + meters (0.594 vs 0.923). Kill rule not met; no registration on this design.

Cause (checked after the run): the binned operator's misfit at the sensors (readings - H P_true). On G71 it is a near
constant offset (RMS 0.72 K, case-to-case SD 0.13 K), which `bayes_ref`'s reference removes. On the hotspot cases it
varies case to case (SD 0.69 K; top die RMS 2.97 K, since the top hotspot moves too), about 7x the 0.1 K noise the
update assumes, so the thermal update is overconfident and pushes the map the wrong way.

## Amendment: misfit-aware noise (3 Dec 2026; written before computing)

Post hoc, exploratory; the kill rule above stays failed. Arms added: `bayes_ref_m` and `bayes_dom_K_m`, the same
updates with the readings' noise variance per sensor = 0.1^2 + (train SD of readings - H P at that sensor)^2 (F62's
DFS_eff noise). Prediction: on B-lozo (training sees hotspot zones, so the misfit SD is learned) `bayes_dom_4_m` beats
`scaled_dom_4` by >= 10%; on B unseen zones (training is G71 only, misfit SD 0.13 K) it stays near `scaled_dom_4`.

### Amendment result (3 Dec 2026; rerun of `dry/domains.py`, original arms identical)

| Buried `pow_rel` | A: bond family | B: unseen zones | B: leave one zone out |
|---|---|---|---|
| `bayes_ref` / `bayes_ref_m` | 0.108 / 0.115 | 1.330 / 1.060 | 0.957 / 0.885 |
| `bayes_dom_4` / `bayes_dom_4_m` | 0.082 / 0.079 | 0.923 / 0.725 | 1.020 / 0.902 |
| `bayes_dom_25` / `bayes_dom_25_m` | 0.070 / **0.065** | 0.846 / 0.748 | 1.036 / 0.966 |
| `scaled_dom_4` (meters alone) | 0.102 | **0.594** | **0.614** |

Prediction wrong: misfit-aware noise helps the thermal update (unseen zones 0.923 -> 0.725) but meters alone still win
on moving hotspots, also when training sees the other zones. **F66 ends as a dry-stage negative.** On fixed-floorplan
programs thermal + meters is the best arm (K 25: 0.065, 40% below thermal alone); on moving hotspots the binned
linear-Gaussian power model is the limit, not the sensors, and no arm gets the map below about 0.6 of its own size.
