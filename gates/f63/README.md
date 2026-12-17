# F63: does a governor on the estimated buried-die peak beat a hottest-sensor governor? (RQ3)

**Verdict: dry-stage negative; no gated run.** F63's kill rule stopped it before any closed loop was built. On G71,
once the hottest buried sensor reading is calibrated, an estimator governor has at most about 0.3 K of guard band to win
back, consistent with the earlier nulls (G62a, G65, G81c); transients, moving hotspots and other stacks are
untested. Step 2 (dynamic headroom) was not run. Design and every
amendment: `draft.md`, each written before its numbers were computed.

Data: G109 g71 train and cal splits only (80 cal cases); no test row was read. Waste of a readout is
q90(gap) - mean(gap) over the cal cases, where gap is true buried peak minus the readout; headroom is raw waste minus
`ridge_map` waste. Kill threshold 0.25 K (G81c's grid step).

## Kill-checks (`dry/headroom.py` -> `dry/out/headroom.json`; `dry/fair.py` -> `dry/out/fair.json`, `dry/out/fair.log`)

| Check | Layout | Headroom (K) | Needed | Outcome |
|---|---|---|---|---|
| 1, first metric (one-sided 90% margins) | G71's 8 buried sensors | 0.444 | >= 0.25 | passed, but a sensor sits 100-160 um from the hotspot |
| 1, waste metric | G71's 8 (`asis`) | +0.021 | >= 0.25 | killed: the 0.444 K was a steady offset |
| 1, waste metric | centre sensor removed (`nocentre`) | +2.279 | >= 0.25 | passed |
| 1, waste metric | grid shifted half a pitch (`shifted`) | +1.786 | >= 0.25 | passed |
| predictability, affine raw readout | `nocentre` / `shifted` | +0.152 / +0.298 | >= 0.25 under both comparators | killed |
| predictability, at the limit (20 hottest cal cases) | `nocentre` / `shifted` | +0.526 / +0.190 | | |

Control: resimulated readings on G71's own layout reproduce the stored ones within 0.04 K on both wastes
(`asis_resim` 0.212 / 0.221 against 0.235 / 0.255).

## What it means

Most of the 1.8-2.3 K headroom on the moved layouts was the spread of the peak rise across programs. A straight-line
correction of the hottest sensor (slope 1.5-1.8) cuts raw waste to about 0.6 K, against `ridge_map`'s 0.3-0.5 K.
Not claimed: anything about moving hotspots (G71's peak never moves), transients, or other stacks; the moved layouts
were chosen by us to put the hotspot between sensors, and the at-limit numbers rest on 20 cases.
