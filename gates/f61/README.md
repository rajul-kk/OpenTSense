# F61: does G106's ring-sensor result hold when the ring self-heats? (RQ1, RQ3)

**Verdict: FAIL (valid), as registered and predicted.** A reader that ignores the ASAP7 ring's self-heating loses
more than the 0.10 K per-chip budget on TT and FF chips. A reader characterised on self-heating silicon recovers
G106's accuracy (at most +0.026 K). The field model still beats the die average on 10 of 10 chips in every profile.

Gated run 3 Dec 2026: `python gates/f61/run.py gates/f61/runs/main 41 50` then `python gates/f61/evaluate.py
gates/f61/runs/main` (light slot, about 2 min). Record: `record/gated/` (copied from `runs/main`). Registration:
`registration.md` (30 Nov; not committed before the run because F61 was held from release by the owner; its sha256
and the other registered files' were written to `prerun_sha256.txt` before launch). Those hashes, and F61's own
entries in `record/gated/manifest.json`, are of the CRLF working copies the run read; git stores these files with LF
endings, so a fresh checkout hashes differently.

## Bars (regulated supply, chips 41-50, both dies)

| Bar | Needed | Result | Holds |
|---|---|---|---|
| 1 Ranking | field model below the average on >= 9 of 10 chips, unmodelled and calibrated | 10 / 10 in both, both dies | yes |
| 2 Unmodelled | every chip's paired increase over off <= 0.10 K | top: 7 of 10 chips above (largest +0.172 K); bottom: 4 of 10 above (largest +0.137 K) | **no** |
| 3 Calibrated | mean increase <= 0.05 K and every chip <= 0.10 K | +0.0007 to +0.020 K top, +0.002 to +0.026 K bottom | yes |

All 13 validity checks hold, including G106 parity (0.2787421800606584 / 0.3209466191934078 K, exact) and the
can-fail control (field RMSE 2.27 K regulated, 6 of 10 wins).

## Paired increase per chip, unmodelled - off (K, signed)

| Die | TT / FF chips (7) | SS chips (3) |
|---|---|---|
| Top | +0.106 to +0.172 | -0.130 to -0.120 |
| Bottom | +0.071 to +0.137 | -0.129 to -0.110 |

SS chips improve because self-heating offsets SS's slow-corner error; the bar is per chip so this cannot hide the
TT / FF loss (L130).

## Reported, not gated (mean field RMSE, K, top / bottom)

| Profile | Regulated | core_g97 squeeze |
|---|---|---|
| off (G106) | 0.312 / 0.359 | 0.486 / 0.467 |
| unmodelled | 0.374 / 0.397 | 0.613 / 0.553 |
| calibrated | 0.322 / 0.369 | 0.496 / 0.478 |
| control | 2.274 / 2.271 | 2.756 / 2.562 |

Die average: 3.213 / 2.985 K in every profile.

## Numerics check (dry, 2 Dec)

Tight numerics move the off periods 0.21-0.71 K from G106's, but the SH - off shift agrees with the registered
default-numerics shift within 0.053 K on all 9 units (`dry/pair_delta.py`, `dry/tight/pair_delta.json`).
Caveat for the release: F61's absolute ring periods carry this numerics offset (0.21-0.71 K against G106), so only
the paired self-heating shift is claimed; the off baseline was not re-run under tight numerics.

## What it means

G106's "no self-heating" assumption is a real limit for an uncalibrated ring: about +0.06 K mean field RMSE on the
regulated supply, up to +0.17 K on a TT / FF chip. Characterising the reader's curve on self-heating silicon removes
it. Not claimed: foundry thermal parameters (ASAP7's; nanosheets heat more), one ring design, steady state, the
sensor's own heating only.
