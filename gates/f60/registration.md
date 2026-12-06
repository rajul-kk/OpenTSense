# F60 registration (written 30 Nov 2026, after the factor-1 and blind dry checks, before any scaled gated number)

### F60: Do G97's nominal-VDD power maps stand with narrow-wire PDN resistance? (RQ1, RQ3) · REGISTERED

- **Why.** G97's worst tile squeeze is 2.55 mV (Ibex) and 5.02 mV (TPU), below its 2.5%-of-VDD threshold (17.5 mV).
  ASAP7's lower metals are about 30 ohm/um (M2: 0.535 ohm/sq at 18 nm); 3 nm-class targets for the tightest lines
  are up to about 500 ohm/um (Semiconductor Engineering, "Big Changes In Tiny Interconnects"), and vias grow too.
  Draft: `draft.md`. This is a sensitivity study with one registered decision; crossing the threshold is the
  informative outcome (it locates where the nominal-VDD assumption stops), not a failure of the pipeline.
- **Change.** `ir_scaled.tcl` = G97's `ir.tcl` with the tech layers' resistance multiplied before PDNSim
  (odb `setResistance`): K_LOW on M1-M3 and V1-V3, K_MID = sqrt(K_LOW) on M4-M7 and V4-V7, M8-M9 and V8-V9
  unchanged. The split and both multipliers are ASSUMED (narrow lines and their vias scale most). Arms K_LOW = 1
  (G97's control), 3, 10, 30 (about 90, 300 and 900 ohm/um on M2). Both designs, every window G97 used (Ibex k0-k4
  at 1,400 ps; TPU W1-W3 at 800 ps), the same layouts, VCDs, image and source models (FULL and BUMPS).
- **Decision (gated): K_LOW = 10, native power, both designs.** **PASS** iff in every window of both designs the
  worst tile squeeze (FULL source, tiles holding >= 0.1% of the window's power: G97's rule) is below 17.5 mV;
  any eligible tile at or above it is **FAIL** ("IR matters to the power maps at this resistance").
- **Validity (INCONCLUSIVE).** For every design, factor and window: G97's checks (grids connected, no error files,
  OpenSTA power equals G100's to 1e-6, PDNSim's within 1%, every located instance covered, supplies 0.7 / 0 V);
  the 14 SCALED lines with the registered factors and G97's tech values (`evaluate.py`); K_LOW = 1 identical to
  G97's `v_VDD_FULL.csv` and `v_VSS_FULL.csv` in every window; and per window squeeze(1) < squeeze(3) <
  squeeze(10) < squeeze(30) <= K_LOW x squeeze(1) (fixed currents, every factor in [1, K_LOW]). A threshold
  crossing is never INCONCLUSIVE.
- **Reported, not gated.** Every factor's worst tile squeeze and decision at native power and at G84's density
  (each window's squeeze times G84's density over G97's, 1.57 Ibex; 3.35 / 3.28 / 3.06 TPU W1-W3, applied before the
  maximum; ASSUMED proportional), and each window's ratio to K_LOW = 1.
- **My prediction.** FAIL for Ibex at K_LOW 10 (about 7x G97's 2.55 mV, from the blind check below); the TPU's
  ratio is unknown, likely similar (about 35 mV). At G84's density both cross at K_LOW 3.
- **A fail means.** At about 300 ohm/um lower metal with ASAP7's grid geometry, static IR is no longer negligible
  for the power maps: a real narrow-pitch design needs a denser or backside grid (F59), or the maps need IR
  feedback. A pass means G97's conclusion holds up to that resistance.
- **Who fixed the choices.** Decision by delegated review, not by the student. The student delegated bar-setting
  to two independent reviewers plus my triage (standing, 29 Nov) and said "ok do all these gates" (30 Nov). Proposals, given the same
  brief independently (`../../../cleanup/f60_bar_brief.md`, untracked): both reviewers preferred a pre-registered
  sensitivity study and, for a binary decision, both chose K_LOW = 10 at native power, both designs, all windows,
  against 17.5 mV, with the density-scaled numbers reported only. Equal, so that rule. Design changes from the
  reviews: `run.sh` checks every VCD and refuses an existing output directory before running (nothing deleted);
  F60's own `evaluate.py` (its provenance, the SCALED-line, parity and monotonicity checks; G97's per-window
  scoring reused); the blind check below; "at" corrected to "below" the 500 ohm/um target in the draft; each
  window's density factor applied before the maximum. From the code review (scoring unchanged): `run.sh` hashes
  each window's inputs (F60's scripts, the image pin, the layout, the VCD) into `inputs.sha256` before PDNSim
  runs, and a window whose recorded inputs differ from the files evaluated is INCONCLUSIVE; G97's evaluator is
  loaded by path. `main()` exercised end to end on a synthetic tree (`dry/exercise.py`: G97's runs as K = 1,
  drops times sqrt(K) for the others): every check reads, parity and monotonicity hold, and one altered input
  hash makes it INCONCLUSIVE.
- **Disclosed from the dry checks.** Factor 1 reproduces G97 byte for byte (Ibex k1, TPU W1; `dry/slice/`). Blind
  check (after both bars were set), Ibex at the tool's default activity (G97's dry case, not a gated window;
  `dry/blind.sh`, `dry/blind_{both,metal,via}/`): worst instance squeeze 12.0 mV at K_LOW 1, 90.7 mV at K_LOW 10
  (7.55x) with both scaled, 36.8 mV metals only (3.06x), 33.6 mV vias only (2.80x): PDNSim uses both. Cost: 40 s
  per Ibex window, 70 s per TPU window, one 2 GB container; the run (4 factors, 8 windows) about 25 min.
- **Not claimed.** Not a 2 nm PDN: grid geometry (strap pitch, widths, via counts) is ASAP7's and only resistances
  move; static only; resistance at the tech file's temperature; no feedback into power or timing.

Amendments go below, dated, each with the reason.

- 30 Nov 2026, result (not an amendment): the single gated run gave **FAIL**, valid (`README.md`, `record/gated/`).
