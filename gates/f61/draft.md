# F61 draft: device self-heating in the ASAP7 ring-oscillator sensor (beyond ASAP7)

Proposed 30 Nov 2026. Builds on G106 (sensors simulated as circuits; "no self-heating" in its Not claimed).

## Question

FinFETs (and nanosheets more so) run hotter than the silicon around them when they switch. A ring oscillator
switches all the time, so it reads its own heat. G106 simulated the ring with BSIM-CMG's self-heating off
(`shmod = 0` in the image's ASAP7 cards, which still carry rth0 0.15 / 0.225, cth0 1.243e-6, wth0 2.6e-7). Does
G106's result (field model beats the average; RMSE 0.28 / 0.32 K regulated) hold when the ring self-heats?

## Change

- `dry/sh.py`: the image's model tree copied with `shmod = 1` and cth0 / 30 (the steady rise is rth x P and does
  not depend on cth; the smaller cth shortens the thermal time constant from about 0.3 us to about 10 ns so the
  ring settles in a short transient); G106's ring deck, period measured after 45 ns. Checked (TT, 25 / 85 C):
  45 ns equals 90 ns to 0.0001 ps; k_cth 10 at 140 ns agrees with k_cth 30 to 0.002 ps; k_cth 100 and 1000 stop at
  the first time step, so 30 is the largest usable k_cth (the smallest usable cth0). Self-heating off reproduces G106's TT periods exactly.
- `dry/sweep_sh.json`: G106's sweep with the 9 ASAP7 ring units G106's derive reads (TT/SS/FF x 0.99/1/1.01 VDD)
  replaced by self-heating ones (about 2 min per unit).
- `derive_sh.py`: two readers, both trimmed once at 85 C as in G106. **unmodelled**: the reader keeps G106's TT
  curve while the chips self-heat (G106's assumption broken). **calibrated**: the reader's TT curve self-heats too
  (characterised on silicon), i.e. G106's derive.py run on the self-heating sweep.
- `run.py`: G106's harness, profiles off (G106) / unmodelled / calibrated, each regulated and at G106's core_g97
  squeeze, one generator so every profile of a chip draws the same corner and read noise (paired). Parity: off,
  regulated, on G106's chips 21-30 at salt 106 reproduces G106's record.

Self-heating at TT, 0.7 V: the period rises 0.161 ps at 25 C and 0.103 ps at 85 C (about 1.1 K and 0.7 K at the
ring's 0.151 ps/K). After the 85 C trim, the unmodelled reader's TT error is +0.48 K at 0 C to -0.29 K at 125 C
(G106: 0); FF worst 2.36 K (G106 1.82), SS worst 3.03 K (G106 3.46). Calibrated: worst error per corner within 0.09 K of G106's.
Supply sensitivity (K per mV) within 0.6% of G106's.

## Dry run (chips 1-5, `dry/profiles/scores.json`)

Parity exact (0.2787421800606584 / 0.3209466191934078 K). Field model below the average in 5 of 5 chips on both
dies in every profile. Mean field RMSE top / bottom (K): off regulated 0.254 / 0.307, unmodelled 0.339 / 0.364,
calibrated 0.264 / 0.317; core_g97: off 0.526 / 0.473, unmodelled 0.664 / 0.582, calibrated 0.535 / 0.484. Paired
per-chip change, unmodelled - off, regulated: TT +0.105 / +0.067 and +0.111 / +0.070, FF +0.167 / +0.134 and
+0.166 / +0.138, SS -0.123 / -0.120 (corners tt ff ss tt ff). Calibrated - off: +0.001 to +0.023 K. Cost: 56 s.

## Lints checked

A4 (one population: same chips, corners, noise and cases in every profile; a shared generator), L110 (k_cth and
t_settle fixed from the convergence check before any harness number), L54 (failed decks not stored; derive refuses
an incomplete sweep), L130 (the self-heating error is signed per corner: report per corner, not only the mean).

## Not claimed

ASAP7's thermal parameters, not a foundry's (nanosheets, with less fin contact, heat more). Self-heating of the
sensor only (not of logic cells feeding the power maps: leakage operating points draw nW, so rth x P is far below
a millikelvin). One ring design (11 stages, 1 fF loads); a ring's self-heating scales with its power, so a slower
ring heats less. Steady state.

## Tight off + SH pair (owner fix, 2 Dec; dry, `dry/pair_delta.py` -> `dry/tight/pair_delta.json`)

Why: tight numerics moved the self-heating-off periods 0.21-0.71 K (at 0.1225 ps/K, TT trim) away from G106's sweep,
so the registered design (both arms at default numerics) might carry a numerics offset. A fresh tight off sweep and
tight SH k30/90 on all 9 ASAP7 ring units (lanes merged into `dry/tight/sh.json`) test that.

| Quantity | Default numerics (registered) | Tight | Largest difference |
|---|---|---|---|
| SH - off period shift, any unit and temperature | 0.064-0.204 ps | 0.063-0.205 ps | 0.053 K (ff/0.99); 7 of 9 units <= 0.02 K |
| Unmodelled reader worst error TT / SS / FF (K) | 0.483 / 3.030 / 2.361 | 0.483 / 3.034 / 2.280 | 0.08 K (FF) |
| Calibrated reader worst error TT / SS / FF (K) | 0 / 3.537 / 1.890 | 0 / 3.541 / 1.809 | 0.08 K (FF) |
| Off reader worst error SS / FF (K) | 3.455 / 1.816 (G106) | 3.460 / 1.729 | 0.09 K (FF) |

Reading: the numerics offset is common to off and SH and cancels in their difference (at most 0.053 K, about half
the registered 0.10 K per-chip budget); FF's worst-case reader error moves by about 0.08 K in every reader alike.
The registered design stands as registered; this is a dry-stage check, not a change to it. Nothing released.
