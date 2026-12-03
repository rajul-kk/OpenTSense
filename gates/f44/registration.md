# F44 (G85) Registration: Die Coupling and Bond Resistance (RQ3)

Written **24 Nov 2026**, after the F44 dry runs (`record/2026-11-24_dry_v1/`, `record/2026-11-25_dry_v2/`) and the
owner's decisions of 24 Nov (decisions 1–4 below, "do recommended", 15:25), and **before** any estimator touches a
`test` split of a bond-tier case set. The draft with the dry results is [draft.md](draft.md).

## 1. Sealing and Single-Pass Rule

- The `test` splits of every case set in section 2 stay sealed until this file, [run.py](run.py) and
  [../../tests/test_f44_run.py](../../tests/test_f44_run.py) are queued.
- The sealed evaluation runs **once**, in one command:
  `python gates/f44/run.py gates/f44/runs/gated` (under a heavy slot). Units are resumable per tier (A17); a unit
  whose stored case sha differs from the case set is refused, never overwritten.
- Each estimator is fitted on its tier's `train` split and scored once on that tier's `test` split.

## 2. Pinned Input Case Sets (A2)

All are under `gates/f44/runs/cases/`, built by `build.py` from the operators of `capture_bond.py`. Every set shares
G109's g71 split (`240/80/80`, 4 test programs: `matmult-int`, `md5sum`, `nsichneu`, `qrduino`), sensor sites,
programs and noise draws; only the operator differs (`dry_floor.load_paired` checks train rows; `run.py` checks test
groups and test power, equality only). [run.py](run.py) refuses to score if any sha differs or any set is missing.

| Role | Case set | R'' (mm²K/W) | Bond t (µm) | CaseSet SHA-256 |
| --- | --- | ---: | ---: | --- |
| Base (G71 as built; = G109 gated g71) | `r13` | 13.33 | 20 | `ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f` |
| Thick tier | `r10` | 10 | 20 | `2c8e9efa543360cfe8c741d090793264c20115fda24b7985c5a953025ec61ba9` |
| Thick tier | `r5` | 5 | 20 | `87cf634e6a86fea8a0df7d313e6f6a2a3e2a9f1e4eecb4a9675c62d6381191e6` |
| Thick tier | `r2p5` | 2.5 | 20 | `83bc9dbb195330a0c455c606a65d7eec34d353ac97c7898a14d7b133d84580d8` |
| Thick tier | `r1p2` | 1.2 | 20 | `1c887b7331f50dcd2388c582ac4a7d1048882367b2e205295763d9ba4b88d88d` |
| Thick tier (top of sweep) | `r0p3` | 0.3 | 20 | `3a3b3b564f64721e20e8a567bc8fc043eef577e702514116ca253d4debb2efc0` |
| Thin twin | `r1p2_thin` | 1.2 | 2 | `d2e60197eab16ab610e99c12b2be61bbbaa64996326331e4e943418db0f29834` |
| Thin twin (owner decision 2) | `r0p3_thin` | 0.3 | 2 | `24d9bba2938820723e86efc58dd7c88f6273314a4d9256408e10328adc7e1b7d` |
| Control 2 (no buried sensors) | `r13_nobur8` | 13.33 | 20 | `d15375556e5a7bf1899d25bd129455adca9ff95b13a690b50fa2df0e5b8c8495` |

`r13_nobur8` is built in memory by `dry_nobur.nobur_child` (G109's `nobur8` sites, 8 sensors, all on `top`); its sha
equals G109's `g71_nobur8` variant (`d1537555…`). `r13` reproduces G109's gated g71 sha (`runs/cases/r13.tier.json`,
`reproduces_g109_g71: true`).

Pinned dry records (floors are read from these, sha-checked by `run.py`):

| Record | SHA-256 | Holds |
| --- | --- | --- |
| `record/2026-11-24_dry_v1/summary.json` | `634d5496c90d21357b8d04d9c6ddd317c4cb5665221180409e890a04a992d325` | `r0p3 − r13` floors |
| `record/2026-11-25_dry_v2/summary.json` | `b2efe54bbadee499bdb1b19ba5b5083955fe31e069bb2f2516230ecb15d3dc91` | `thick − thin` floors |

floor-v2 (`r13`, `r1p2`, `r1p2_thin`, `r0p3`, `r0p3_thin` × 3 fold seeds, `rc=0`, 204–261 s per unit,
`record/2026-11-25_dry_v2/run.log`) reproduces v1 on the four shared tiers: 350 scores, contrasts, CI bounds and DFS
values agree to at most 2.24e-13 absolute (A15).

## 3. Frozen Estimators

G110's core set from `opentsense/bench/learned.py::REGISTRY`, unchanged: `average`, `field_model`, `bayes_power`,
`bayes_ref`, `ridge_map` (α by 5-fold grouped CV inside `train`). The two **primary** estimators are `bayes_ref` and
`ridge_map`. Primary die: `bot` (buried).

## 4. Statistic, Floors and Bars

**Statistic** (`run.contrast`): per test program, the median per-case metric; a contrast `A − B` is the mean over the
4 programs of the paired per-program difference; 95% CI from 10,000 group-bootstrap resamples (`seed = 0`,
`dry_floor.boot_ci`).

**Floors** (owner decision 3): the fold-seed floor SD only, frozen from the dry records. It is the SD over 3 fold
seeds of the paired contrast in grouped 5-fold CV inside train. Both arms share programs, folds and noise, so the
floor covers fold assignment only and is small; the group-bootstrap CI is the binding check. No noise-redraw floor.

| Floor | Estimator | floor SD | 3 × floor | Source |
| --- | --- | ---: | ---: | --- |
| `r0p3 − r13`, `bot` `pow_rel` | `bayes_ref` | 0.002674 | 0.008023 | v1 `tiers.r0p3.vs_base` |
| `r0p3 − r13`, `bot` `pow_rel` | `ridge_map` | 0.004692 | 0.014075 | v1 `tiers.r0p3.vs_base` |
| `r1p2 − r1p2_thin`, `bot` `pow_rel` | `bayes_ref` | 0.000076 | 0.000229 | v2 `thin_pairs` |
| `r1p2 − r1p2_thin`, `bot` `pow_rel` | `ridge_map` | 0.000228 | 0.000683 | v2 `thin_pairs` |
| `r0p3 − r0p3_thin`, `bot` `pow_rel` | `bayes_ref` | 0.000164 | 0.000491 | v2 `thin_pairs` |
| `r0p3 − r0p3_thin`, `bot` `pow_rel` | `ridge_map` | 0.000303 | 0.000909 | v2 `thin_pairs` |

**Bars** (thresholds are constants in `run.py`, the single source, A9):

| Bar | Rule | Dry (train CV) |
| --- | --- | --- |
| **Primary** | For **both** `bayes_ref` and `ridge_map`: buried `pow_rel` `r0p3 − r13` has 95% CI lower bound `> 0` **and** diff `≥ 3 × floor` | `bayes_ref` +0.1235 [+0.090, +0.161]; `ridge_map` +0.0725 [+0.044, +0.121] |
| **Trend** | For **both**: Spearman of the buried `pow_rel` score against R'' over the 6 thick tiers `≤ −0.8`. A constant series has no trend (NaN) and fails | −1.0 and −1.0 |
| **Control 2** (owner decision 1) | `ridge_map` buried `peak_err_K`: `r13_nobur8` `> 0.30 K` **and** `r13` (with buried sensors) `< 0.25 K` | 0.543 K (fold seed 0) vs 0.184 K |
| **Thin confound** (owner decision 2; flag, not a pass/fail bar) | For each pair `r1p2 − r1p2_thin`, `r0p3 − r0p3_thin` and each primary estimator: `|diff| > 3 × pair floor` flags lateral spreading in the thick high-k bond as a confound | `r1p2`: `bayes_ref` +0.000036, `ridge_map` +0.000134 (no flag). `r0p3`: `bayes_ref` +0.00179 > 0.000491 (**flag predicted**; 1.4% of its primary diff), `ridge_map` +0.000432 (no flag) |
| **DFS** (owner decision 4) | Reported per tier and die (`dfs_reported`), not gated | buried ρ = −1.0 (follows from the trend) |

## 5. Verdict Rule

- **No result** (the runner stops before writing `result.json`; recorded as INCONCLUSIVE) if any pinned sha or dry
  record differs, a set is missing, test cases differ beyond the operator, or a unit cannot be built or read.
- **INCONCLUSIVE** if any primary `pow_rel` or Control 2 `peak_err_K` value on `bot` is non-finite.
- **INCONCLUSIVE** if Control 2 fails: the run could not show that the peak measure separates a layout with buried
  sensors from one without. (Owner, 25 Nov: a can-fail control that does not fail gives INCONCLUSIVE, for F44 and
  open3d G4b alike.)
- Otherwise **PASS** if Primary and Trend both hold; **FAIL** if either does not.
- A thin-confound flag does not change the verdict. If raised, the README restates the R'' effect as an upper bound
  on the bond-resistance effect (part of it may be lateral spreading in the 20 µm high-k layer).
- A dry prediction that turns out wrong is recorded, not a failure in itself.

## 6. What This Gate Does Not Claim

- One stack (G71, two 3 × 3 mm dies). S2/S4 have their own bond tables and are not tested.
- The test split has only **4 programs**, so the group bootstrap has few distinct resamples and the CI is coarse. A
  CI lower bound above 0 means all or nearly all 4 programs move the same way, not a population estimate.
- The floor covers fold assignment only (owner decision 3), not a new noise draw or new programs.
- PACT has isotropic conductivity: the thick tiers model the bond as a 20 µm layer of `k = t / R''`, which also
  spreads heat sideways. The thin twins measure that, at two tiers only.
- PACT is the only solver (cross-solver checks are G87's). No claim about real bond technologies beyond R''.
- The secondary G110 ranking per tier is reported, not gated: every estimator's score per tier, die and metric is
  in `result.json` `reported_scores`.

## 7. Cost and Lints

- Cost: 9 test units, each one fit per estimator on the 240 train cases. A dry CV unit (5 folds × 5 estimators) took
  193–565 s with a 2.21 GB peak working set (`D:\Work\job_scheduler.md`, F44 dry-floor row). A test unit is about one
  fold's work, so the sealed run should take about 6–17 min (estimate, not measured) with peak RAM under 3 GB.
- Lints checked:
  - **A2:** every case set and both dry records sha-pinned and checked before scoring.
  - **A4:** one split source (G109 g71); train rows checked by `load_paired`, test groups and test power by `run.main`.
  - **A5:** test program ids are the bootstrap groups.
  - **A9:** thresholds live once, in `run.py`; this file quotes them.
  - **A14:** the runner refuses an `OUT_DIR` that already holds `result.json` (single pass); the record is copied to
    `record/gated/`.
  - **A15:** `r13` reproduces G109's gated g71; floor-v2 reproduces v1's shared entries.
  - **A17:** each unit stores its case sha and reuse refuses a different one; `result.json` (with `end_marker`, both
    dry-record shas and the floors used) is written once, by atomic replace, after every unit is read.
  - **A25:** README numbers cite `record/gated/result.json`.
  - **L93/L94:** pinned units; non-finite inputs give INCONCLUSIVE, NaN trends are written as `null`.
  - **L97:** a constant series is reported as no trend, never as a passing rank.
