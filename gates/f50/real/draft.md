# F50 part (b) draft: real clock gating on the Ibex die

Started 27 Nov 2026 (owner: "do part b"). Part (a) is closed (PASS, `../README.md`, registration `#438`); nothing
here changes it. Part (b) is a new gate with its own bars and registration.

## Question

Does a real clock-gated Ibex (gate cells inserted in synthesis, clock tree rebuilt, routed at TT 1,400 ps) give power
levels and maps like part (a)'s emulated arms, and do G110's estimators score the same on it as on the ungated die?

## Flow (stop at the first failed step)

1. **Synthesis only** (`flow.sh synth`): G99's ibex config with `INFER_CLKGATES=1`. Yosys `clockgate -liberty`
   picks the ICG from the Liberty files and ties `SE` low. Checks: ICG count, flops moved under ICGs, `SE` ties.
2. **Full route** (`flow.sh all`) at 1,400 ps TT: WNS >= 0 as G99 required, ICGs present in `6_final`, CTS buffers
   below the gated outputs.
3. **One-program smoke** (crc32, then idle) through G81b's Verilator build and OpenSTA power, reusing G109's hex and
   windows. Can-fail checks: `RESULT` and `done_cycle` equal G109's log; the annotated pin count covers the gated
   clock nets; a flop under a closed gate shows about zero clock-pin power in an idle window.
4. **Capture all 20 programs** (sims + power, resumable per program, inputs hashed), as F46 did, so the sealed run
   holds no unproven heavy step. Dry scripts refuse test programs.
5. **Dry comparison on train/cal**: real per-window power against part (a)'s `ungated`, `flop`, `tree` levels
   (where it lands, not assumed to be inside the bracket: ICG cell power and a rebuilt tree are new); map shape;
   case sets via `g84/make_cases.py` in both arm types (A27): G84's budget, and the budget scaled by the train-median
   gated level; train-only CV of G110's estimators as in `../dry/estimators.py`.
6. Bars to the owner, registration queued, sealed test scoring.

## Design notes

- **Confound (A4):** the gated layout is a new placement, so region shares and `ibex_loc.csv` change for reasons other
  than gating. The contrast is "gated design vs ungated design". Whether to add an ungated re-route to size the
  placement effect is decided after step 2 (does a plain rerun of G99's flow reproduce its layout?).
- **Region toggles:** G81b counts data-net toggles sampled at the falling edge, so the gated clock nets (ICG outputs)
  must stay out of region counts like the root clock. Checked at step 3.

Lints checked: A4 (contrast stated as design vs design), A10 (smoke cost measured before the 20-program capture),
A15 (same scripts and pinned image as G99/G109), A17 (per-program resume, hashed inputs), A19 (ICG dont-use read in
every later stage before overriding anything), A26 (test captures loaded and checked before registration), A27 (both
budget arm types, train-median watts printed), A28 (real gates act per cycle by construction).
