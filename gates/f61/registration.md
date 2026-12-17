# F61 registration (written 30 Nov 2026, after the dry runs and the convergence sweep, before any gated number)

### F61: Does G106's ring-sensor result hold when the ring self-heats? (RQ1, RQ3) · REGISTERED

- **Why.** G106 simulated the ASAP7 ring oscillator with BSIM-CMG self-heating off (`shmod = 0`; the cards carry
  rth0 0.15 / 0.225, cth0 1.243e-6, wth0 2.6e-7). A ring switches all the time and reads its own heat. Draft:
  `draft.md`. Two readers bracket what a designer would do: **unmodelled** keeps G106's TT period curve while the
  chips self-heat (G106's assumption broken); **calibrated** characterises its TT curve on self-heating silicon.
- **Change.** `dry/sh.py`: the image's model tree with `shmod = 1` and cth0 / 30 (the steady rise is rth x P and
  does not depend on cth; the smaller cth only shortens the time constant so the ring settles in a short
  transient), G106's ring deck, the period measured from 45 ns. `dry/sweep_sh.json`: G106's sweep with its 9 ASAP7
  ring units (TT / SS / FF x 0.99 / 1 / 1.01 VDD) replaced. `derive_sh.py`: the two readers' errors in G106's
  derive format, both trimmed once at 85 C. `run.py`: G106's harness (G84's cases, average vs field model, test
  split, group bootstrap, 10,000 resamples), profiles **off** (G106), **unmodelled**, **calibrated** and
  **control** (below), each on the regulated supply and at G106's core_g97 squeeze. One generator for every profile,
  so a chip draws the same corner and read noise in each (paired). unmodelled and control are told off's noise for
  the chip and supply (a reader unaware of self-heating); off and calibrated their own. Chips 41-50, salt 161
  (unseen). `evaluate.py` scores it.
- **Gated (regulated supply, both dies, chips 41-50).** **PASS** iff all three hold:
  1. **Ranking:** in unmodelled and in calibrated, the field model's RMSE is below the average's (95% interval
     below 0) on at least 9 of 10 chips.
  2. **Unmodelled:** on every chip, unmodelled field RMSE minus the same chip's off field RMSE is at most 0.10 K
     (an accuracy budget equal to the read-noise sigma; per chip, so an SS improvement cannot hide a TT / FF loss).
  3. **Calibrated:** that paired increase for calibrated has mean over chips at most 0.05 K and is at most 0.10 K
     on every chip.
  Otherwise **FAIL**.
- **Validity (INCONCLUSIVE, not FAIL).** G84's case set (sha256 `f5941ad7…`); chips 41-50; salt 161; c = 15; every
  run present (parity and every profile x supply x chip); 10,000 resamples; every number read finite (RMSE and
  peak error of both estimators, the comparison interval, told noise); the same corner per chip in every profile
  and supply; all three corners drawn among chips 41-50; G106 parity (off, regulated, chips 21-30, salt 106: mean
  field RMSE 0.2787421800606584 / 0.3209466191934078 K to 1e-12, corners ff x 6, tt x 2, ss x 2, 10 / 10 wins on
  both dies); the run's recorded input hashes (every loaded `opentsense` module, G106's files, the derives, sweep,
  scripts, this file and `evaluate.py`) equal the files evaluated; and the **control** fails: control errors = off
  + 15 x (unmodelled - off) (every corner worse than off: at c = 10 SS is still below off), told off's noise, must
  exceed even the looser bar on each die (mean paired increase > 0.20 K or a chip > 0.25 K).
- **Reported, not gated.** core_g97 for every profile; each profile's wins, field and average RMSE, told noise; the
  paired increase per chip and per corner, signed (L130); the profiles' error tables.
- **My prediction.** **FAIL** on bar 2: in the dry runs every TT and FF chip's unmodelled increase was +0.07 to
  +0.17 K, at or above 0.10 K on the top die (SS -0.12 K). Bars 1 and 3 hold (dry: 5 / 5 wins in every profile;
  calibrated +0.001 to +0.023 K).
- **A fail means.** A reader that ignores the ring's self-heating loses more than 0.1 K of G106's accuracy on TT
  and FF chips. G106's "no self-heating" is then a real limit, and the reader must be characterised on
  self-heating silicon. If bar 3 holds, that calibration recovers G106's accuracy. A pass means self-heating is
  below the read-noise budget even unmodelled.
- **Who fixed the choices.** Bars by delegated review, not by the student. The student delegated bar-setting to two
  independent reviewers plus my triage (standing, 29 Nov) and said "ok do all these gates" (30 Nov). Proposals,
  given the same brief independently (`../../../cleanup/f61_bar_brief.md`, untracked; the brief carried the dry
  numbers):
  - reviewer 1: gate unmodelled, regulated; >= 9 / 10 wins; every chip's increase <= 0.10 K; no control needed (the
    dry unmodelled arm already breaches the bar).
  - reviewer 2: gate unmodelled and calibrated, regulated; >= 8 / 10 wins; unmodelled mean increase <= 0.20 K and
    every chip <= 0.25 K; calibrated mean <= 0.05 K and every chip <= 0.10 K; a c = 15 control that must fail.
  Rule: equal, else the stricter. Taken part by part: both profiles gated (reviewer 2), 9 / 10 wins (reviewer 1),
  the unmodelled 0.10 K per chip (reviewer 1), the calibrated limits (reviewer 2), the control (reviewer 2), parity
  to 1e-12 (reviewer 1). Design changes from the reviews: unmodelled and control told off's noise; the control arm;
  `sh.py` returns an explicit success flag (empty or partial SPICE output was accepted before) and checks cth0 and
  ngspice aborts; `derive_sh.py` checks the exact unit set; every loaded module hashed and one attempt per run
  directory; F61's own `evaluate.py`; convergence on all nine units (below); the draft's "smallest usable" corrected
  to the largest usable k_cth. From the code review of the merged bar (bars unchanged; the reviewer kept 0.10 K with
  the told-noise change): `evaluate.py` requires the expected input hashes (F61's files, the derives, G106's and
  G84's scripts, the scoring modules), compares parity with the two numbers above (not G106's result file), checks
  each die's resample count, the interval's shape and order and each corner field, maps unreadable scores to
  INCONCLUSIVE, and checks that unmodelled and control were told off's noise per chip and supply; `run.py` refuses
  a directory with existing output and requires the input hashes after the run to equal those before (scoring
  imports no further module; checked on the dry cases).
- **Disclosed from the dry runs (chips 1-5).** v1 (`dry/profiles/`, before the design changes): parity exact; 5 / 5
  wins in every profile; field RMSE regulated off 0.254 / 0.307, unmodelled 0.339 / 0.364, calibrated 0.264 /
  0.317 K. v2 (`dry/profiles_v2/`, the registered code before the code review; `evaluate.py dry/profiles_v2 --dry`): every validity check
  holds, re-evaluated with the reviewed `evaluate.py` (parity exact, told noise equal, control fails: paired increase +0.55 to +2.68 K); unmodelled 0.338 / 0.364 K told 0.561 K,
  per-chip increase TT +0.105 / +0.068 and +0.111 / +0.071, FF +0.166 / +0.134 and +0.165 / +0.138, SS -0.124 /
  -0.121 K; calibrated +0.001 to +0.023 K. Bar 2 fails on the dry chips; bar 3 holds. v3 (`dry/profiles_v3/`, the registered
  code after the code review): every score equal to v2's, every validity check holds.
- **The verdict is nearly decided before the run.** The corner draw for chips 41-50 at salt 161 was read before
  registering (population, not scores; `sensor_circuit.draw_corner`): ff, tt, ff, ss, ss, ff, ff, tt, ss, tt (4 FF,
  3 TT, 3 SS). All three corners are drawn, so that validity check holds. The paired increase is set mostly by the
  corner (dry FF +0.13 to +0.17 K), so bar 2 is expected to fail. The run's information is bars 1 and 3, and the
  per-corner sizes of the unmodelled and calibrated shifts on unseen chips.
- **Convergence (all nine units).** Rule fixed before reading the sweep: `dry/converge.py` compares the k_cth 30 /
  45 ns sweep the derives use against a k_cth 10 / 140 ns sweep of the same nine units and seven temperatures. Each
  period difference is turned into kelvin by the unit's own dP/dT; the limit is 0.02 K and will not move. If a unit
  exceeds it, that unit is rerun at k_cth 10 with a longer settle, to separate under-settling from a real cth
  dependence. If the k_cth 30 sweep is the one off, it is re-swept, re-derived and re-dried, and the reviewers see
  it again before registration. Result: CONVERGENCE_PLACEHOLDER
- **Cost.** About 1 min for chips 1-5 (light slot, 1 GB); the gated run about 2 min.
- **Not claimed.** ASAP7's thermal parameters, not a foundry's (nanosheets heat more). The sensor's self-heating
  only, not the logic's. One ring design (11 stages, 1 fF loads). Steady state.

Amendments go below, dated, each with the reason. Never re-run until it passes.
