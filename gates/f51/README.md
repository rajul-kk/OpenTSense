# F51 (part a): conformal margins on S2's DRAM dies under real DRAM traffic, on unseen programs

**Verdict: PASS** (2 Dec 2026; `runs/main/result.json`, copied to `record/main/result.json`, sha256 `b45fb40b...`).
Margins calibrated on F49's real-DRAM S2 build covered every case of five programs new to the benchmark on d0, d1
and d2 (`dwr_pool` coverage 1.000 on each, bar >= 0.75), every program included. All 11 validity checks held.
**Caveat:** four of the five programs barely touch DRAM (7-30 transactions), so the evidence under heavy DRAM traffic
is one program, `qurt` (below). The DRAM traffic is simulated from each program's own CPU run (F49's chain), not
measured on hardware.

Registration: [registration.md](registration.md) (bars from two independent checks, stricter per part;
registered 2 Dec; wording edited 9 Dec, see "Wording edit"). Design and dry runs: [draft.md](draft.md).

## In plain terms

S2 is a stack of 8 DRAM dies (d0-d7) on a logic die (`base`). `ridge_map` estimates each die's temperature map from its
sensors. A conformal margin is a half-width added around each estimate, sized on calibration programs so that
the case's error score falls inside it for a stated share of cases. The score is the largest absolute temperature
error anywhere on the die's map (max over the map). F51 asks whether margins sized on F49's real-DRAM programs still
hold on programs never seen before, whose DRAM traffic is simulated from their own CPU runs inside the sealed run.

## Gate (sealed, one run; statistic: per die, each program's covered fraction, mean over the 5 programs, then over 3 seeds)

| Die | Refit `dwr_pool` (alpha 0.10) | Bar | Refit `ctrl_median` (alpha 0.50, validity control) | Must be | Half-width, seeds 0/1/2 (K) |
|---|---|---|---|---|---|
| d0 | **1.000** | >= 0.75 | 0.657 | < 0.75 | 0.54 / 0.57 / 0.51 |
| d1 | **1.000** | >= 0.75 | 0.653 | < 0.75 | 0.82 / 0.98 / 0.88 |
| d2 | **1.000** | >= 0.75 | 0.620 | < 0.75 | 1.04 / 1.20 / 1.04 |

Source: `result.json` `arms.refit.<die>.dwr_pool` / `ctrl_median` (`group_mean`, `half_width_K`).

| Validity check | Result |
|---|---|
| Pins (295 inputs, image id) at start and at end; pins.json sha256 `0cfc1f3c...` | hold (`checks.pinned_at_start`, `pinned_at_end`; `pins_changed_at_end` empty; `pins_sha256`) |
| F49's DRAM chain on the 16 train+cal programs equals `f49/dry/banks-v3` bit for bit | holds (`checks.trcal_banks_equal_banks_v3`) |
| Recipe reproduces G109's `s2` and F49's `s2_real` | holds (`checks.recipe_reproduces_*`) |
| PACT plumbing <= 0.01 K, every die | holds, max 0.0050 K (`checks.plumbing_K`, `plumbing_K`) |
| Normalisation = G84's 12 train programs; real maps complete; test sets (5 groups x 20); paired noise | hold (`checks.norm_is_g84_train`, `real_maps_complete`, `seeded_test_set`, `real_test_set`, `paired_noise_streams`) |

Counts and limits: registration sections 3, 4 and 8. Run time 2372 s (`wall_s`).

## Reported, outside the verdict

**Per program (refit, d0 / d1 / d2; `arms.refit.<die>.<method>.per_program`).** `dwr_pool` 1.0 on every program and
die. `ctrl_median` is 0.0 on `qurt` on every die, and 0.50-0.95 on the others. So the margin at nominal 50% never
covers `qurt`, while the one at nominal 90% does. `qurt`'s zero is what holds the control under 0.75: over the other
four programs alone it would be 0.821 / 0.817 / 0.775.

| Program | DRAM transactions | DRAM die power (W) | vs train+cal range 1.442-2.910 W |
|---|---|---|---|
| bs | 9 | 1.441 | below |
| cover | 7 | 1.441 | below |
| newlib-log | 9 | 1.441 | below |
| qsort | 30 | 1.445 | within |
| qurt | 30,284 | 3.658 | above |

Source: `result.json` `dram.<program>.txn`, `power_tags.train_cal_range_W`,
`power_tags.programs.<program>.{dram_die_W_mean,dram_power_range}`.

**Deeper dies and base (refit `dwr_pool`, `group_mean`).** d3 1.000, d4 0.980, d5 0.943, d6 0.943, d7 0.893, `base`
0.940. The misses are all on `qurt`: 0.900 on d4, 0.717 on d5 / d6, 0.467 on d7, 0.70 on `base`. Median max-over-map
error (`arms.refit.<die>.median_err_K`) grows from 0.127 K (d0) to 0.514 K (d7), and 0.627 K on `base`.

**Frozen arm** (`s2` seeded fit -> real test; `arms.frozen`): coverage 0.000 on every die, median error 0.60 K (d0) to
2.78 K (d7).
As registered (section 1), this zero confounds the source shift with the bank-layout change (16 banks against 8 plus an
IO strip), so it is not read as evidence about traffic.

**Seeded arm** (`s2` -> seeded test; `arms.seeded`): `dwr_pool` 0.987-1.000 on every die.

## Against the dry and the predictions

The dry's leave-one-program-out on train+cal (`dry/lopo_a_v2.json`) gave refit `dwr_pool` 0.96-0.99 on every die, a
half-width median of 0.58 K on d0, and `ctrl_median` 0.53-0.57. On d0-d2 the gated run matches: coverage 1.000 (dry
0.964-0.982), d0 half-width 0.51-0.57 K, `ctrl_median` 0.62-0.66. On d5-d7 and `base` gated coverage is below the dry
(0.893-0.943 against 0.972-0.991), from `qurt`.

## What this does and does not show

- Shows: on S2, margins calibrated with real DRAM traffic in the calibration set still cover d0-d2 on five unseen BEEBS
  programs, including one (`qurt`) whose DRAM power is above every calibration program's.
- Does not show: coverage under broad heavy traffic. Four of the five programs leave DRAM nearly idle, and the deeper
  dies miss on `qurt` (d7 0.467). The pass is per the registered conjunction on d0-d2 only.
- The margins are wide (d2 about 1.0-1.2 K), and full coverage at alpha 0.10 means they over-cover here.
- Seeded -> real transfer (frozen arm) is not evaluated as a claim (layout confound).
- The programs are from BEEBS (Embench's parent suite), a suite shift on top of the program shift; `bs` and
  `newlib-log` have very short kernels, so their runs are mostly start-up code (registration section 6).
- Disclosures: registration section 6. `run.py`'s docstring line 9 is stale (section 6); the code is authoritative.

## Files

| File | What |
|---|---|
| `run.py` | gated runner and scorer (registered sha256 `78744ce9...`, registration section 8) |
| `pins.json`, `dry/make_pins.py` | pinned inputs and their builder |
| `dry/test_guards.py` | 13 guard tests of the runner (registration section 8) |
| `record/main/result.json` | the gated record (the run folder `runs/main` holds traces and case sets, untracked) |

## Wording edit (9 Dec 2026, after the run)

Internal process notes were removed from the files below after the run. Bars, validity rules, seeds, data and code
logic are unchanged; only prose (in code, docstrings) changed. The pins and records hold the digests at the run, so
`check_pins.py` and pin checks now report these files as changed:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `gates/f51/registration.md` | `37bdde796932a3ea68d3e7d6a801261c322f5c1a0ccc3ed0e7e49f4b6dca77b7` | `75b47cd745872ffb21ceabdfa7c9b21b652b84229e89002b32ada4ac8a82450c` |
| `gates/f51/dry/test_guards.py` | `5a39e6d2652659b2d89ad0cacf470e905e69950d2b5e1b383c9b0fdc92db04aa` | `c1758ddde35acfc8613f747b19d24b12e7353d1be3116560afee0502492d4a2f` |
