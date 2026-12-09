# F51 (part a) Registration: conformal margins on S2's DRAM dies under real DRAM traffic, on unseen programs

Registered 2 Dec 2026 after the dry runs (`dry/lopo_a_v2.json`, `dry/runcheck-v9/result.json`), the student's scope
(`draft.md` "Scope") and the bars from two independent checks, taking the stricter answer per part (`draft.md`
"Bars"). This file is snapshotted for commit before the sealed run; the run starts only after that.

## 1. Claim

**Unseen-program coverage under real DRAM traffic on d0-d2.** Margins are calibrated on F49's real-DRAM S2 build
(`s2_real`) and tested on five programs new to the benchmark: never used in design, fitting, calibration or tuning,
and with no DRAM trace, map or score. Their CPU capture exists (section 2). Real DRAM is not held out in the gated
arm; only the programs are. The seeded -> real transfer is the frozen arm, reported only. Its dry coverage is 0.000 on
every die, and the seeded and real maps differ in bank layout (16 banks against 8 plus an IO strip), so that zero
confounds source shift with layout change and is not read as evidence about movement (`draft.md` "Bars",
item 2).

## 2. Sealing and single pass

- **Programs:** `bs`, `cover`, `newlib-log`, `qsort`, `qurt` from BEEBS (commit `049ded9f`, GPL-3.0-or-later),
  chosen by the rule in `draft.md` "Fresh programs" (draw order from rng 5151, first five eligible), before any build
  or run. Eligibility looked only at build, `verify_benchmark` and cycle count at repeat 1. The full draw order was
  printed by `capture/select.py` but not saved; its source here is the draft's record (miniz first and ineligible,
  then qsort, bs, cover, newlib-log, qurt) and `capture/beebs/SOURCE.txt` (the first ten programs in draw order).
  `capture/elig.log` lists programs in completion order (parallel), not draw order.
- **What exists before the run:** the gated capture `capture/runs/v2` (G81b's Ibex gate-level simulation: scaled hex,
  run logs, timelines, per-window CPU power). No request trace, DRAM energy, DRAM map, case set, temperature or score
  of these programs exists; they are computed **inside** the gated run, after this file is snapshotted (as in F49).
- **Case seed:** 5152 (the dry uses F46's 89).
- `run.py gated` writes only to `gates/f51/runs/main`. It refuses to start if that directory is not empty, and takes an
  exclusive `started` marker there before reading any input, so a second or concurrent start, or one after a process
  that died, is refused. It first checks that `pins.json` has the sha256 registered in section 8 (given on
  the command line), so no entry can be dropped from it; then every pinned input and the simulator image id are checked at start, and again at the end
  against the same mapping loaded at start (`pins.json`); a missing or differing file is INCONCLUSIVE, the paths named
  in `invalid` (start) or `pins_changed_at_end` (end). An invalid check writes an INCONCLUSIVE record with its reason;
  any other error or stop after start (an exception, an interrupt, a helper's `sys.exit`) writes a FAIL record
  (`failed_control`). Validity errors raised inside reused helpers (G81f's control in `banks.compute`,
  `build_cases.dyn_mean`'s pin annotation, `make_cases.dram_maps`' window count, `probe.group_splits`' leak check) are
  of this kind: FAIL, never PASS, as is any error while the run fingerprints its own code. A `started` marker with no
  `result.json` (power loss, a kill the process cannot catch) is a FAIL. Either way, never a re-run.
- Order: (1) snapshotted for commit with their exact current content (git hash-object): the imported modules, then
  `run.py`, `pins.json`, `dry/make_pins.py`, `dry/test_guards.py`, `draft.md` and this file last, as for F46 and F49;
  (2) one run after the registration is snapshotted;
  (3) evaluation from `result.json`. Pinned data (capture, banks, case sets) stays on this machine, fixed by sha256.

## 3. Inputs (`pins.json`: full sha256 of every file; the run exits INCONCLUSIVE if any differs)

`pins.json` is built by `dry/make_pins.py` from the clean dry record `dry/runcheck-v9`: every input that record
hashed except its own outputs and F46's capture (the dry's programs); every repo module the run imported (the record's
`code_sha256`, so the dry ran exactly the pinned code); the pre-seal references F49's helpers read (banks-v3, G81f's
energy fit and per-program references, G81e's train+cal request traces, G109's TT timelines, G81b's cycle-count
record, S2's base-die floorplan `configs/floorplans/hbm3_base.yaml`); the gated capture's files for the five programs; and the `opentsense:g93a` image id the dry ran, by which the gated run launches the simulator (never by
tag). make_pins refuses a record without all ten dry checks, pre-seal references that differ from the fingerprints
the dry replay saved, or a program whose power reports are not exactly one per listed window.

| Input | Role |
|---|---|
| `gates/f49/runs/gated/s2_real.npz` | refit arm: fit and calibration (train+cal, 16 groups incl. `idle`, 320 cases) |
| `gates/g109/runs/gated/s2.npz` | frozen and seeded arms: fit and calibration |
| `gates/f49/runs/gated/banks/*` | G109 programs' DRAM energies: the pre-seal rebuild of `s2_real`, and the 12 normalisation programs of the fresh build (the same files) |
| `gates/f49/dry/banks-v3/*`, `gates/g81f/...`, `gates/g81e/runs/step1-main/<program>/req.txt.gz` | pre-seal references for the replay of F49's DRAM chain |
| repo modules in `code_sha256` (e.g. `gates/g84/make_cases.py`, `gates/f46/build_cases.py`, `gates/f49/dry/banks.py`, `opentsense/power/*`, `opentsense/bench/*`) | builder, DRAM chain and scorer |
| `gates/g84/dry/cases.json`, `gates/g81b/runs/g109-ibex-tt/*`, `gates/g109/runs/op-s2/*`, `gates/g93/stacks.py` | G84's split and normalisation, G109's CPU inputs, S2's operator |
| `configs/floorplans/hbm3_base.yaml` | S2's base-die floorplan (size, power budget), read by the S2 build |
| `gates/g81e/runs/step1-main/sim/obj/simv` | the request-trace simulator |
| `gates/f51/capture/runs/v2/{windows,sw,<program>/{power,timeline.csv,run.log}}` | the five programs' capture |
| `gates/f51/run.py` | the scorer |

The pins are this working copy's bytes. `gates/g84/dry/cases.json` is CRLF here and LF in git, so a fresh clone
would fail the pins by design; the run is on this machine.

## 4. Method (F46's procedure, unchanged)

- **Pre-seal (before any test-program trace):** F49's DRAM chain on the 16 train+cal programs equals
  `f49/dry/banks-v3` bit for bit; the run's recipe fed G109's inputs reproduces G109's `s2` and F49's `s2_real`
  array for array; PACT plumbing <= 0.01 K; the normalisation programs equal G84's 12 train programs. CPU `med` and
  DRAM `k` come from those 12 only, never from the test programs.
- **Test build:** request traces (G81e step 1 on the capture's hex; cycle count must equal the capture's); the
  capture timeline's windows are 1000-cycle steps whose negated last row is the run's cycle count + 1 (G81b's
  convention, true on all 10 F46 and F51 captures); per-window, per-bank DRAM energies (F49's chain at G109's TT
  clock, dies d0-d7 seeds 1-8); the controller's timing check on every die (a violation is INCONCLUSIVE); every die
  has at least as many DRAM windows as timeline rows. The energy after the last timeline row (backlog share, per
  program and die) is a reported diagnostic with no bar, and must be finite. Every test program must have a complete,
  finite real map for all 20 segments and all of d0-d7 (`make_cases.dram_maps` would otherwise keep a seeded map).
  Paired test sets: `seeded` (F46's recipe) and `real` (DRAM dies replaced by the real maps).
- **Test-set checks:** split all `test`; groups = the five programs, exactly 20 cases each; no group shared with
  train+cal; sensors, R, dies and map shape equal `s2_real`'s; finite T and readings; the paired noise streams equal.
  PACT plumbing per die must be finite and <= 0.01 K.
- **Scoring:** `ridge_map` fitted once on all train+cal; score = max-over-map absolute error per die; calibration from
  4 grouped out-of-fold folds x seeds 0, 1, 2 (`f46/dry/probe.py`); half-widths `dwr_pool` (alpha 0.10) and
  `ctrl_median` (alpha 0.50). Every out-of-fold score, test prediction, error and half-width must be finite
  (INCONCLUSIVE otherwise).
- **Statistic:** per die, each program's covered fraction, the equal-weight mean over the five programs, then the
  mean over the three seeds (`group_mean`).
- **Arms:** refit (`s2_real` -> real test; gated), frozen (`s2` -> real test; reported), seeded (`s2` -> seeded test;
  reported).

## 5. Bar and verdict

| Die | Refit `dwr_pool` | Refit `ctrl_median` |
|---|---|---|
| d0, d1, d2 | >= 0.75 on each (conjunction) | < 0.75 on each |

The bar is F46's form, max(0.75, 0.90 - sqrt(0.09 / K) - 3 x dry seed SD) with K = 5: the floor 0.75 on every gated
die (it binds for any seed SD >= 0.0053; the dry's is 0.015-0.033).

- **INCONCLUSIVE** if any validity check fails, or refit `ctrl_median` >= 0.75 on d0, d1 or d2.
- **PASS** iff refit `dwr_pool` >= 0.75 on each of d0, d1, d2.
- **FAIL** otherwise, including a crash after start, or a `started` marker with no `result.json`.
- **Reported, outside the verdict:** d3-d7 and `base`; the frozen and seeded arms; half-widths per die and seed;
  per-program coverage; median max-over-map error; each program's mean DRAM-die power, per-segment maximum and `base`
  power, tagged `below` / `within` / `above` the 15 active train+cal programs' range. If the verdict is not PASS, the
  record also gives the coverage over the `within` programs ("unavailable" if none). The verdict stays on all five.

## 6. Disclosed

- G81c's schedules and F50's gating are dropped as sources (`draft.md` "Scope").
- A suite shift (BEEBS, not Embench) on top of the program shift; BEEBS is Embench's parent suite.
- `bs` and `newlib-log` have very short kernels (89 and 55 cycles at repeat 1), so their scaled runs mostly repeat
  `initialise_benchmark`; admitted by the fixed rule.
- The dry's seed SD averages 15 different calibrations per seed, so it understates the gated run's seed jitter; this
  does not move the bar (floor). The dry has K = 15 calibration groups, the gate 16. The dry's frozen arm is refitted
  per left-out program; the registered frozen arm fits once on all 16 train+cal groups.
- `gates/g84/make_cases.py` and several package modules had working-copy edits; their exact bytes are pinned by
  sha256 and already snapshotted (section 2).
- F46's five programs were judged spent by check 2 (F46 scored them on S2); they are used only in the dry, as the
  seeded recipe's end-to-end check (its seeded set equals F46's `s2_workload`, sha256 987199d6...).
- Machine standby pauses the run (runcheck-v8 paused 2 h 10 min after a lid close and completed identically). A
  keep-awake request stops idle sleep but not a lid close, so the gated run is started only with the lid kept
  open, with a 90 min budget (the dry's active time is 29-43 min); a stop is a FAIL record, never a re-run.
- `run.py`'s docstring line 9 still says any failure before scoring is INCONCLUSIVE; the code and section 2 are
  authoritative (unexpected errors and stops are FAIL). Left unedited so the registered `run.py` stays the dry's.
- Thread settings: the run uses the default thread settings, as F49's builds (the bit-for-bit pre-seal checks would
  catch a BLAS rounding change and stop the run as INCONCLUSIVE).

## 7. Command (from `opentsense/`, once, default thread settings, expected 90 min)

```
python gates/f51/run.py gated gates/f51/runs/main 0cfc1f3c527e8b5c26e0f6b5be42b9be332f21141d918c776376c394237a4d7a
# record: gates/f51/runs/main/result.json; the third argument is the registered pins.json sha256 (section 8)
```

## 8. Pre-registration checks (1-2 Dec 2026; no test-program number computed)

| Check | Result | File |
|---|---|---|
| Leave-one-program-out dry on train+cal (15 programs) | refit `dwr_pool` 0.96-0.99 on every die, half-width median 0.58 K (d0) to 1.70 K (`base`); `ctrl_median` 0.53-0.57; frozen 0.000 | `dry/lopo_a_v2.json` |
| Full run in dry mode on F46's programs (registered `run.py`) | all 10 checks hold (incl. `real_maps_complete`; seeded set = F46's `s2_workload`); arms and power tags identical to runcheck-v4 to v8; 40 code modules hashed; simulator launched by image id sha256:76e26852...; v9 ran in 2368 s (the earlier v8 paused 2 h 10 min in machine standby and completed identically) | `dry/runcheck-v9/result.json` |
| Guards: unregistered or partial pins refused; the gated run refused without the digest; missing, changed or image-id mismatches named; misaligned timeline refused; any stop (exception, interrupt, `sys.exit`) writes a FAIL record and the marker refuses a retry; an invalid check writes an INCONCLUSIVE record and returns; a missing module does not stop the record; an interrupt or error while hashing code writes a FAIL record | 13 tests pass | `dry/test_guards.py` |
| BEEBS eligibility and capture | 5 programs eligible in draw order; capture v2 checks all ok | `capture/elig.log`, `capture/runs/v2/check.log` |

Registered code (sha256): `run.py` 78744ce922d34d41de8cd5131f975febec942c1a4c2ceef3d1c425594759674f; pins: 0cfc1f3c527e8b5c26e0f6b5be42b9be332f21141d918c776376c394237a4d7a (`pins.json`, 295 inputs plus the image id, from `dry/make_pins.py` f72d09fa0b9a8a747b9df1f3dcffeb531ac81804be45e861c44fb287dbb9b781; `dry/test_guards.py` 5a39e6d2652659b2d89ad0cacf470e905e69950d2b5e1b383c9b0fdc92db04aa).

_Wording edited on 9 Dec 2026, after the run, to drop internal process notes; bars, rules, seeds
and pins unchanged (see README)._
