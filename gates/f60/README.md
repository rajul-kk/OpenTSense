# F60: Static IR Drop with Narrow-Wire PDN Resistance (RQ1, RQ3) — **FAIL** (valid)

- **Date:** 30 Nov 2026
- **Verdict:** **FAIL**: "IR matters to the power maps at this resistance". With the lower metals and vias 10 times
  as resistive (K_LOW = 10), the worst tile squeeze is 22.02 mV on Ibex and 41.33 mV on the TPU. Both are above
  G97's 17.5 mV threshold (2.5% of VDD). The result is valid: every check holds (`result.json` `valid: true`).
- **Registration:** [registration.md](registration.md) (queued `#488` before the single run; queue numbers are the commit queue's metadata).
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `7f4bd714…`),
  [record/gated/manifest.json](record/gated/manifest.json), [record/gated/run.log](record/gated/run.log).
- **Run:** `bash gates/f60/run.sh gates/f60/runs/main ibex "1 3 10 30" "k0 k1 k2 k3 k4"`, then the TPU with
  `"W1 W2 W3"`, then `python gates/f60/evaluate.py gates/f60/runs/main`. One heavy slot (2 GB container); 32
  PDNSim runs, 01:31 to 01:59 by the run directory's file times; `run.log` gives 34-90 s per run, about 27.5 min
  in all. Each window's `inputs.sha256` (in the gitignored
  run directory) was written before its PDNSim run. `manifest.json` hashes `registration.md` as queued in `#488`.

All result numbers below come from `record/gated/result.json`. The squeeze is the VDD drop plus the VSS rise in one tile.
"Worst" means the worst tile, among tiles holding at least 0.1% of the window's power, over all windows (FULL
source; G97's rule).

## What was tested

G97 found static IR drop negligible for the power maps at ASAP7's wire resistance. F60 multiplies the PDN layer
resistances before PDNSim runs. M1-M3 and V1-V3 get K_LOW; M4-M7 and V4-V7 get √K_LOW; M8-M9 and their vias are
unchanged. At K_LOW = 10, M2 goes from about 30 to about 300 Ω/µm. Published 3 nm-class targets for the tightest
lines are up to about 500 Ω/µm. The grid geometry is ASAP7's, and only the resistances change.

## 1. Validity (all hold)

| Check | Ibex | TPU |
|---|---|---|
| G97's checks per window and factor (grids connected, power equals G100's, PDNSim's within 1%, instances covered, supplies 0.7 / 0 V) | yes | yes |
| 14 SCALED lines with the registered factors and G97's tech values | yes | yes |
| Each window's inputs (scripts, image pin, layout, VCD) hashed before PDNSim equal the files evaluated | yes | yes |
| K_LOW = 1 identical to G97's voltage files (sha256), every window | yes | yes |
| squeeze(1) < squeeze(3) < squeeze(10) < squeeze(30) ≤ K × squeeze(1), every window | yes | yes |

## 2. Decision (gated: K_LOW = 10, native power)

| Design | Worst squeeze per window (mV) | Worst | Share of VDD | Below 17.5 mV? |
|---|---|---|---|---|
| Ibex (k0-k4) | 20.85, 22.02, 20.76, 21.33, 15.40 | **22.02** | 3.15% | no |
| TPU (W1-W3) | 41.33, 41.12, 39.45 | **41.33** | 5.90% | no |

## 3. Every factor (reported)

| K_LOW (M2 Ω/µm, about) | Ibex native (mV) | Ibex at G84's density | TPU native | TPU at G84's density | Ratio to K = 1 |
|---|---|---|---|---|---|
| 1 (30, G97) | 2.55 | 4.0 | 5.02 | 16.8 | 1 |
| 3 (90) | 7.01 | 11.0 | 13.43 | **45.0** | 2.67-2.75 |
| 10 (300) | **22.02** | **34.6** | **41.33** | **138.5** | 8.17-8.71 |
| 30 (900) | **63.99** | **100.5** | **118.59** | **397.3** | 23.4-25.4 |

Bold marks a value at or above 17.5 mV. G84's density factors (1.57 for Ibex; 3.35 / 3.28 / 3.06 for TPU W1-W3)
assume the squeeze is proportional to power density. The ratio to K = 1 is close to K_LOW itself (8.2-8.7 at 10).
So most of the drop sits in the lower layers, even though the top two are unscaled.

## What it means

At about 300 Ω/µm on the lower metals, with ASAP7's grid geometry, static IR is no longer negligible for the
nominal-VDD power maps. Both designs cross 2.5% of VDD at native power: Ibex 3.15% and the TPU 5.9%. The threshold
sits between K_LOW 3 and 10. At G84's stacked-die power density, the TPU already crosses at K_LOW 3. Ibex stays
below until K_LOW 10. A real narrow-pitch design would need a denser or backside grid (F59), or the power maps
would need IR feedback.

**Prediction check.** I predicted FAIL for Ibex at about 7× G97 (blind check, default activity: 7.55×). It came out
8.6×. For the TPU I predicted about 35 mV; it came out 41.33 mV (8.2× G97's 5.02 mV). I also predicted both designs would cross at K_LOW 3 at G84's density. That was wrong for Ibex (11.0 mV).

## Not claimed

This is not a 2 nm PDN. The grid geometry (strap pitch, widths, via counts) is ASAP7's, and only resistances move.
The layer split and both multipliers are assumed. The analysis is static only. Resistance is at the tech file's
temperature. There is no feedback into power or timing, and the density scaling assumes proportionality.

_Wording edit (9 Dec 2026, after the run): internal process notes removed from the registration and from comments in `dry/blind.sh`. No code logic changed; the bytes the pins and records hold are in git history._
