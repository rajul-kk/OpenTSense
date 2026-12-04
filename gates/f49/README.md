# F49: G110's estimators on S2's DRAM dies with real DRAM traffic

**Verdict: FAIL** (27 Nov 2026; `runs/gated/result.json`, copied to `record/gated/result.json`). With real DRAM
traffic, `ridge_map` stays under the power bar on 7 of 8 DRAM dies but misses the 0.5 K peak bar on 5 of 8. One test
program, nsichneu, draws 6.34 W per DRAM die, more than twice any train/cal program (xgboost, 2.91 W); the peak misses come from it
(post-hoc, below).

Registration: [registration.md](registration.md) (owner's bars, 27 Nov). Design and dry runs: [draft.md](draft.md).

## In plain terms

S2 is a stack of 8 DRAM dies on a logic die. The temperature sensors sit on each die; the estimators infer each die's
full temperature and power map from them. G109/G110 gave the DRAM dies synthetic power maps that vary by +-15%
at random. F49 replaced them with maps built from the programs' real memory traffic (cache misses through a DRAM
controller and an energy model), scaled so that the typical training program still draws S2's 1.5 W per die.
Real traffic is far less even: a few programs hammer the DRAM, so the estimators meet power levels they never saw in
training, and their errors grow.

## Gate (sealed, one look; statistic: mean over the 4 test programs of each program's median per-case error)

| DRAM die | d0 | d1 | d2 | d3 | d4 | d5 | d6 | d7 | Bar |
|---|---|---|---|---|---|---|---|---|---|
| ridge_map peak error, real (K) | 0.192 | 0.274 | **0.535** | **0.765** | **0.775** | **0.663** | 0.210 | **0.540** | <= 0.5 |
| ridge_map power error, real | 0.310 | 0.314 | **0.366** | 0.325 | 0.297 | 0.314 | 0.326 | 0.337 | <= 0.35 |
| ridge_map peak error, seeded (K) | 0.023 | 0.036 | 0.049 | 0.074 | 0.167 | 0.208 | 0.233 | 0.319 | (reported) |
| ridge_map power error, seeded | 0.050 | 0.050 | 0.060 | 0.079 | 0.081 | 0.067 | 0.066 | 0.064 | (reported) |

Bold = over the bar. Source: `result.json` `gate.per_die` and `arms.seeded.scores.ridge_map`.

| Control | Result |
|---|---|
| Pre-seal: train/cal energies equal the dry's `dry/banks-v3` bit for bit | holds |
| Pre-seal: seeded rebuild equals G109's S2 (sha `f5e8caf0…`) | holds |
| Test programs' energies reproduce G81f's stored energies at 1 GHz (<= 1e-9) | holds |
| All 4 test programs scored, every gated value finite | holds |
| By construction (not a control): train-median DRAM die power, real arm | 1.500 W |

Dry prediction (train CV): PASS, ridge_map peak 0.136-0.361 K and power 0.261-0.295. **Wrong**: the dry's 16
programs topped out at 2.91 W per die (xgboost); test program nsichneu draws 6.34 W.

## Reported

| ridge_map, real / seeded | d0 | d1 | d2 | d3 | d4 | d5 | d6 | d7 |
|---|---|---|---|---|---|---|---|---|
| peak error | 8.5x | 7.6x | 10.8x | 10.3x | 4.6x | 3.2x | 0.9x | 1.7x |
| power error | 6.2x | 6.3x | 6.1x | 4.1x | 3.7x | 4.7x | 4.9x | 5.2x |

(`reported.ratio_real_over_seeded`.) The other estimators move the same way (`arms.*.scores`): `field_model` real peak
0.20-0.87 K (seeded 0.02-0.33), `bayes_ref` real peak 0.10-1.43 K and power 0.29-0.35 (seeded 0.03-0.46 K,
0.04-0.10). Base die, ridge_map: peak 0.388 -> 0.403 K, power 0.037 -> 0.090.

Test programs' mean DRAM die power on `real` (`reported.test_program_dram_die_W`): matmult-int 1.62 W, md5sum 1.48 W,
nsichneu 6.34 W, qrduino 1.49 W. Controller backlog past a program's end: at most 0.03% of its energy (qrduino).

## Post-hoc diagnostic (after the verdict; changes nothing)

[diag_programs.py](diag_programs.py) rescored the gated `real` set per test program (it reproduces the gated per-die
scores to 1e-9; `runs/gated/diag_programs.json`):

- **Peak error:** nsichneu 0.58-2.70 K on d0-d5 and d7 (0.135 K on d6). The other three programs stay at 0.046-0.485 K
  on every die.
- **Power error:** spread across programs. matmult-int 0.43-0.55 and nsichneu 0.38-0.53, against md5sum and qrduino
  0.15-0.24. matmult-int draws only 1.62 W, so the power misses are not only about the level.

So the peak failure comes from one program, also by far the most power-hungry (a likely cause, not isolated here
from its map's shape); the power error is broader. Estimators trained on 12 programs (4 more for calibration) do not
cover the range real DRAM traffic spans.

## What this does and does not show

- It shows seeded DRAM maps flatter the estimators badly: on real traffic ridge_map's peak error grows 1.7-10.8x
  on 7 dies (0.9x on d6) and its power error 3.7-6.3x, and
  one unusual program is enough to push the buried DRAM dies over 0.5 K.
- It does not show the estimators fail on DRAM dies in general: 4 test programs, one of them extreme; the bank
  floorplan is assumed (8 banks, 1 x 4, plus IO); the 8 dies share one program's traffic through 8 controller
  schedules; the energy model is LPDDR4 (within 3.4e-4 of DRAMPower), not HBM; the 1.5 W scale is S2's assumption.
- Not run: the physical-scale arm and the H0 (no cache) traffic arm (`draft.md`).

## Run notes

- First attempt stopped at the pre-seal sha check (`runs/gated.log`): I had set `OMP_NUM_THREADS=4`, and the sensor
  readings differed from G109's by at most 3.6e-14 K in 1,873 of 28,800 values (a console comparison at the time, not
  saved; the first build was overwritten by the rerun). Suspected cause: thread-count rounding in BLAS. No test
  program's DRAM energies had been computed and no test case scored (the seeded set itself is G109's, test cases
  included). Rerun with default threads, as the dry and G109 ran (`runs/gated-2.log`): 114 s.
- Lints added: none new; the thread-count rounding is an instance of the existing bit-identical-rebuild rule (A15).
