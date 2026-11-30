# G109: benchmark v2 case set (DRAFT, 23 Nov 2026; freeze by Fri 15 Jan 2027)

Plan rank 1a (`../../../gates-plan.md`, row 1). Merges G81f (variety) and G82 (cva6). This gate builds the
case set that G110 scores and then freezes it. Its bars are **integrity bars only**. No estimator is compared on the
new test groups before the freeze.

## A2 inventory (23 Nov, checked on disk)

| Input | Where | Corner / clock | Count | Gap |
|---|---|---|---|---|
| Ibex whole-program activity (20 programs, 4×4 region toggle timelines, 20 OpenSTA windows each) | `gates/g81b/runs/main` (record `g81b/record/`) | **old G72 layout** (fast corner, 900 ps); `build_sim.sh` reads `gates/g72/runs/main` | 20 programs, 419 windows | **Not on the TT layout.** G100 has TT maps for kernels k0-k4 only (`g100/record/ibex-1400/maps.npz`: `def`, `k0`-`k4`, 32×32). |
| Ibex TT layout artefacts for a rerun | `g100/runs/ibex-1400/{sim/ibex/netlist.v, sim/models_ibex, power/ibex_loc.csv}` | TT, 1,400 ps (G99 PASS) | 1 | Same file layout as G72's, so G81b's `build_sim.sh` takes it by path |
| TPU workload maps | `g100/record/tpu-800/maps.npz` (`W1`-`W3`, 32×32) | TT, 800 ps (G100 PASS) | 3 | none |
| cva6 maps | G52/G75 (k0-k2) | **FF** (G75 row in `gates.md`) | 3 kernels | FF only. The corner is stated, never compared with TT designs (plan row G82) |
| 3D two-die stack (G84's) | `configs/stacks/g71_3d.yaml`, operator `g71/runs/main/3d/operator/pact.A.npz` | | 1 | none |
| Consumer stacks S2 (HBM-like), S3 (2.5D, 37 regions), S4 (3-tier) | `gates/g93/stacks.py` (built in code, powers ASSUMED per comments) | k(T) and 10% leakage in G93 | 3 | They carry their own assumed die powers, not Ibex/TPU maps. See decision D4 |
| Sensor profiles (ring osc, dVBE, corners, supply squeeze) | `gates/g106/dry/profiles/`, `g106/run.py` | | 6 profiles | none |
| G84 split | `g84/dry/cases.json` `programs_by_split` (12 / 4 / 4, idle in train) | | 20 | Normalisation used the **suite** median, including test programs (G84 disclosure) |

## Decisions (provisional, under the owner's 23 Nov delegation: "do the rest and finsh the task graph without me having to prompt you"; each is a dated row in `../../../goals.md` decisions and can be changed until the freeze)

- **D1 Ibex activity on TT.** Rerun G81b's pipeline unchanged on G99's ibex-1400 layout:
  - the same 20 programs, windows and Verilator harness;
  - OpenSTA at TT with G99's SDC.
  This is a new heavy job (A10). G81b took 5.9 h on the old layout. Before the full run, a one-program probe
  measures wall time and peak RAM. If the full run cannot finish by 20 Dec, fall back to G81b's timelines scaled
  per window by G100's k0-k4 TT/old ratio, labelled as such.
- **D2 TPU.** G100's TT `W1`-`W3` maps, as G84 used G72's.
- **D3 cva6.** G75's FF maps for k0-k2. Every cva6 case is tagged `unseen-design`, with corner FF in the manifest.
  cva6 never enters train or cal.
- **D4 Stacks.**
  - G84's 3D two-die stack (G71 operator, linear G⁻¹P, as G84) holds the seen-stack cases.
  - S2/S3/S4 come from `g93/stacks.py` with Ibex/TPU maps placed as die power, so the workloads stay real. The
    operator is the linearisation at the G93 nominal point; k(T) and leakage are reported as the model-error gap,
    not folded into truth.
  - S4 (3-tier) is the held-out `unseen-stack` tag.
  - Open: which die of S2/S3 carries which design. This is fixed in the dry run, before any case is scored.
- **D5 Split.**
  - Keep G84's pinned `programs_by_split`. G79 tuned on train/cal and scored on G84's test programs, and G102-G108
    used G84's set, so a new split would leak their test.
  - The power normalisation (G84's "suite median") is computed from **train programs only**.
- **D6 Sensors.** Track R layouts per protocol §1.1:
  - uniform 4 / 8 / 16 per die;
  - G104 keep-out;
  - no sensor on the buried die.
  Readings from G106's circuit profiles, with the profile id in each case.
- **D7 Swapped-stack set (B1).** The same programs with the two dies' powers swapped on the 3D stack. This separates
  depth from power for G73's DFS ranking. It is reported in G110, not here.
- **D8 Protocol `[decide]` defaults (provisional):**
  - held-out groups: G84 test programs, cva6 and S4;
  - grouped CV: K = 5;
  - primary metrics: buried-die peak error and buried-die power error;
  - aggregation: the mean over groups;
  - α = 0.1;
  - transient cases: their own window format (G79's), not this one;
  - both tracks.
  Still open for the owner before the freeze: the "median difference" wording flagged in the protocol's number check.

## Integrity bars (fixed at registration, not tuned)

1. **A2:** every case's inputs resolve to an inventory row by sha256; per-design total power is within 1e-3 of its
   G100/G75 record total.
2. **L23 population:** no test program, cva6 kernel or S4 case appears in train or cal; normalisation inputs are
   train-only (checked by an assert, and a deliberately leaked build must fail it).
3. **Regression:** the v2 builder with v1 inputs rebuilds G84's case set to its recorded sha256 (the check G106 already
   ran), so the refactor changes nothing it should not.
4. **Plumbing:** each stack's operator matches a full solve of one case within its G93/G71 bar.

## Lints checked

- **A2:** the inventory above; bar 1.
- **A4:** one split source (G84's pin), bar 2.
- **A5:** `case_id`, program and profile ids are kept end to end.
- **A9:** the split and normalisation are defined in one module.
- **A10:** the D1 probe before the full run.
- **A14:** a new record directory.
- **A15:** bar 3.
- **A16/A17:** per-program units in the rerun.
- **A22:** grids fixed per stack before any case file.
- **A25:** this inventory cites paths.

## D1 probe (23 Nov, `record/probe-v1-timing.json`, `record/probe-v1-sims.log`)

The probe ran crc32 alone on G99's ibex-1400 layout (`G81B_SRC=gates/g100/runs/ibex-1400`,
`G81B_LAYOUT=../../_build/g99/asap7-ibex-1400`).
- **Correctness and coverage:** checksum correct (`result=00000000 done=1`), 20 of 20 windows, and every window
  annotated 68,306 pin activities. The old layout annotated 70,206; the netlist differs.
- **Time:** build 479 s, idle pass 79 s, sim 290 s (983,657 cycles, about 3,400 cycles/s), and power 164 s for 20
  windows (8.2 s each). Total 1,015 s.
- **Projection (A10):** G81b's 23.4M cycles at 3,400 cycles/s, run two at a time, take about 1 h. Its 419 windows at
  8.2 s take about 57 min. With the build, the full run is about 2.3 h, well before 20 Dec. D1's fallback is not
  needed.
- **Not measured:** peak RAM. The full run claims 4 GB, records its peak, and runs after open3d G2 has had the
  heavy slot.

## Builder v2, step 1 (23 Nov; `dry/v1_check.json`, `dry/v2_dry.json`)

- **Bar 3 holds.** `make_cases.py` with the v1 spec rebuilds G84's `cases.npz` byte for byte (sha `ef8d193c…`; case
  set sha `f5941ad7…`). It takes 64 s with a 1.49 GB peak.
- **v2 dry build** (still on the old CPU activity): the split equals the pin; normalisation uses the 12 train
  programs (idle included, as in v1); the case set sha is `8826d4f4…`.
- **Scale stays G71's.** Block powers keep G71's absolute values (CPU 1.07 W, TPU 6.94 W). The TT maps change each
  case's spatial shares and the power relative to other programs, not the stack's total power. The 60-66% Ibex and
  22-26% TPU power drop at TT is therefore not in the case set. That is a deliberate choice (it keeps G84's thermal
  range), recorded here and open until the freeze.

## D4 settled provisionally (23 Nov, from `dry/stacks-note.md`)

| Stack | Map on which die | Operator build | Tag |
|---|---|---|---|
| S2 (HBM-like, 20 W) | Ibex on `base` (8 W); `dram.die_map` on d0-d7 (1.5 W each) | about 1 min, under 1 GB host RAM after one PACT matrix capture | seen-stack |
| S4 (3-tier, 45 W) | TPU W1-W3 on `top` (20 W) and `bot` (10 W); Ibex on `mid` (15 W, buried) | about 105 s, about 1.4 GB | **unseen-stack** (held out) |
| S3 (2.5D, 780 W) | **dropped from v2** | 8.29 GB RSS on Kaggle (G93 probe) and no local slot for it | none |

- **Why S3 is dropped:** it is the only stack that needs Kaggle, and S2 plus S4 already cover a seen and an unseen
  stack. It can return as a dated amendment if G110 needs a 2.5D tag.
- **Fixed before any case file (A22), per the note:**
  - bins and sensors on powered silicon only;
  - area-weighted rectangular resampling with `np.array_split` bin edges, because 22, 21 and 15 cells do not divide
    by 10;
  - linearisation at 358.15 K;
  - each operator captured once from PACT in Docker, sha-pinned.
- **Host reference (G71 operator, SuperLU):** factor 64.6 s; solves take 62.8 ms per right-hand side; peak 1.39 GB.

## Dry build on TT activity (23 Nov, `check.py`, `dry/tt_*.json`)

- **D1 rerun:** the 20 programs on G99's TT layout ran in 9,633 s (`record/ibex-tt/`). G81b's own bars pass: every
  checksum is correct, annotation is 100%, and the lowest test Pearson is 0.981 (crc32). Mean dynamic power is 5.66 to
  7.06 mW, a 1.25× spread across programs.
- **Operators:** S2 and S4 were captured once in Docker (`capture_op.py`; S2 30×30 grid with 9 dies, S4 61×59 with
  3 dies).
- **Case sets** (400 cases each; train-only median 6.20 mW):

  | Stack | Split (train/cal/test) | Case set sha | Build time |
  |---|---|---|---|
  | g71 | 240/80/80 | `ad8dcd19…` | 51 s |
  | S2 | 240/80/80 | `f5e8caf0…` (cropped, 22×22) | 22 s |
  | S4 | 0/0/400 (unseen-stack) | `78c630bb…` (cropped, 15×21) | 51 s |

- **Bars 1-4 all pass.** Bar 4's limit is 0.01 K on every stack. The first dry check used 1e-6 K on S2/S4 and failed
  at 0.0050 K, because each reference field is PACT's printed output, rounded to 0.01 K, as on G71. That limit was a
  mistake in the check, fixed before registration. No case changed.
- **Review Q, all fixed before registration:**
  - S2/S4 fields and operators are cropped to powered silicon. They had been 46% (S2) and 91% (S4) air, which
    diluted the RMSE.
  - Bar 1 now requires the inventory's inputs: the pinned split, the TT activity record by sha, and G100's TPU maps
    with totals within 1e-3 of G100's record. Before, it only checked that recorded hashes were self-consistent.
  - Bar 2 now opens each `.npz` (sha), checks that S4 is all test / unseen-stack, and checks that no G84 test program
    lands in train or cal.
- **Open for G110 (the scorer, not this case set):**
  - S4 has no training cases on its own stack, so `bench/score.py` refuses it (`score.py:50-52`). G110 must define
    unseen-stack scoring: an R-only or zero-shot estimator, or a prior carried over from another stack.
  - On S2 the seven DRAM dies count as buried but carry only scaled nominal power. G110 reports per named die
    (`base` on S2, `mid` on S4) instead of pooling every buried die.

## Next

1. Full D1 run: all 20 programs, G81b's evaluator, record under `record/ibex-tt/`.
2. Builder v2: extend `gates/g84/make_cases.py` and `opentsense/bench/cases.py`; do not copy them.
3. Dry run, registration, gated build, freeze.
