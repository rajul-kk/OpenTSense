# G110 Registration: Learned vs Classical Estimators on Benchmark v2

Written **24 Nov 2026**, after completing G109 (`g109-amend`: Parts A, B, C, D7) and the G110 dry runs (`dry/floor-v1-summary.json`, `dry/unseen-v2.json`, `dry/controls-v1.json`), and **before** any estimator touches the sealed `test` splits or `s4.npz`. Design choices follow decisions rows 18 and 19 (`../../../goals.md`, provisional until the 15 Jan 2027 freeze).

## 1. Sealing & Single-Pass Rule

- `s4.npz` (`0/0/400` all `test`), `cva6.npz` (`0/0/60` all `test`), and the `test` splits of `g71`, `s2`, `g71_swapped`, and all sensor variants under `gates/g109/runs/amend/` remain sealed until this file, [run.py](run.py), and [../../tests/test_g110_run.py](../../tests/test_g110_run.py) are queued.
- The sealed evaluation runs **once** in a single command (`python gates/g110/run.py gates/g110/runs/gated`), covering both the ideal-sensor gated sets (matching `floor-v1` and G84–G108) and the amended realistic-sensor, layout, `cva6`, and `g71_swapped` sets in one look at the held-out fields.

## 2. Pinned Input Case Sets (A2)

Every CaseSet SHA-256 below is checked by [run.py](run.py) before scoring:

### Primary Gated Sets (Ideal 0.1 K & Realistic `p_asap7_ring`)

| Role | Path | Split (`tr/cal/te`) | Primary die | CaseSet SHA-256 |
| --- | --- | --- | --- | --- |
| Ideal seen (`g71`) | `gates/g109/runs/gated/g71.npz` | `240/80/80` (4 test groups) | `bot` | `ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f` |
| Ideal seen (`s2`) | `gates/g109/runs/gated/s2.npz` | `240/80/80` (4 test groups) | `base` | `f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32` |
| Ideal unseen (`s4`) | `gates/g109/runs/gated/s4.npz` | `0/0/400` (20 test groups) | `mid` | `78c630bb897e9c31fb1ca9e402d75cfffe561b065c3a73e8ff3abd5497891b6d` |
| Realistic seen (`g71`) | `gates/g109/runs/amend/g71_p_asap7_ring.npz` | `240/80/80` | `bot` | `bf5988e634b6dfca57b0d1ff7b90124ba67789bc3794a693320fbfed01cf27b8` |
| Realistic seen (`s2`) | `gates/g109/runs/amend/s2_p_asap7_ring.npz` | `240/80/80` | `base` | `177edcd49f037539eeeb2ad477c3fb391cc175710a5835868d02c0b9e0109ea9` |
| Realistic unseen (`s4`) | `gates/g109/runs/amend/s4_p_asap7_ring.npz` | `0/0/400` | `mid` | `6f4fa16dce2f22393658a8a354c7a4a5d07bcdedb323d4da36fb979a954a1a16` |

### Reported Extension & Variant Sets (Scored in the Same Sealed Pass, Not Gated)

| Role | Path | CaseSet SHA-256 |
| --- | --- | --- |
| Unseen design (`cva6`, **FF corner**) | `gates/g109/runs/amend/cva6.npz` | `68fe61519c762dd94999b05df0959ef80cfea792599d9fec4a0b1e2557783e39` |
| D7 swapped stack (`g71_swapped`) | `gates/g109/runs/amend/g71_swapped.npz` | `794ea0ab732176768ab3d5d767c2dc274b5a9ee3023132540088cccb57b9a2d8` |
| `g71` layouts (`u4`, `u16`, `nobur8`, `keepout8`) | `gates/g109/runs/amend/g71_*.npz` | `47e3453f…`, `7b0aafbb…`, `d1537555…`, `77c5b282…` (full SHAs in `g109/record/amend/variants.json`) |
| `g71` profiles (`p_ihp_ring`, `p_ihp_dvbe_1pt`, `p_ihp_dvbe_2pt`) | `gates/g109/runs/amend/g71_p_*.npz` | `5aa512f4…`, `1371ee54…`, `f56695c2…` |
| `s2` layouts (`u4`, `u16`, `nobur8`) & profiles | `gates/g109/runs/amend/s2_*.npz` | `b72e04ac…`, `77488d6b…`, `46497632…`, `48bcb354…`, `d11083aa…`, `d4fd8316…` |
| `s4` layouts (`u4`, `u16`, `nobur8`) & profiles | `gates/g109/runs/amend/s4_*.npz` | `1d582be7…`, `6f13eaf8…`, `be2b8c6e…`, `208b29ae…`, `029b38b1…`, `1bdb6ddf…` |

`u8` variants are omitted because `u8 == parent.sensors` was verified on all three stacks in `g109-amend`.

## 3. Frozen Estimators & Hyperparameters

- **Seen stacks (`g71`, `s2`, `g71_swapped`; plus `cva6` predicted from `g71`'s trained models):**
  - Incumbents (frozen at G84 settings in `opentsense/bench/estimators.py`): `average`, `field_model`, `bayes_power`.
  - New classical & learned (`opentsense/bench/learned.py`): `bayes_lw`, `bayes_ref`, `ridge_map` ($\alpha \in 10^{-9}\dots 10^4$, 27 log-spaced points via 5-fold grouped CV inside `train`), `mlp` / `mlp_s1` / `mlp_s2` (2-layer width `{64, 256}` × decay `{10^{-4}, 10^{-2}}`, 5-fold grouped CV inside `train`, 3-seed mean over group medians), and the near-miss control `ridge_map_a10000` (fixed $\alpha = 10^4$).
  - Supplementary layout/profile sweep runs the 7 core estimators (`average`, `field_model`, `bayes_power`, `bayes_lw`, `bayes_ref`, `ridge_map`, `mlp`).
- **Unseen stack (`s4` and all `s4_*` variants; `gates/g110/unseen.py`, zero training cases):**
  - `ridge_map` and `mlp` are **not applicable** (input/output dimensions are stack-specific).
  - Applicable estimators: `nominal` (floor, uniform nominal power density at the G93 floorplan die total), `matern_l0.2` (Matérn 3/2 on die-fraction bin centres with frozen $\ell = 0.2$ from `dry/unseen-v2.json`), `tikhonov_nominal` (GCV about nominal mean), `bayes_carried` (sample covariance carried from `s2`'s `base` train cases to `s4`'s `mid`, Matérn on `top`/`bot`), `bayes_lw_carried` (Ledoit-Wolf carried covariance).

## 4. Primary Contrasts, Floor SDs, and Decision Rules

Statistic (as coded in `opentsense/bench/metrics.py::bootstrap_diff`): mean over groups of each group's median, paired per case (`A - B`, so negative favours `A`), 10,000 group bootstrap resamples (`seed = 0`). For `mlp` (3-seed mean), each group's score is the mean across seeds `{0, 1, 2}` of that seed's group median, matching `dry/floor.py`.

Floor SDs are frozen from `dry/floor-v1-summary.json` (grouped 5-fold CV inside `train`, 3 fold seeds × 3 MLP seeds). A contrast verdict is:
- **`holds`**: $|{\text{diff}}| \ge 3 \times \text{floor\_sd}$ **and** the 95% group-bootstrap CI excludes 0 (for deterministic `s4` contrasts without a rerun floor: 95% CI excludes 0 over the 20 programs).
- **`ties`**: $|{\text{diff}}| < 3 \times \text{floor\_sd}$ (seen-stack contrasts with a rerun floor).
- **`inconclusive`**: otherwise.

Holm-Bonferroni adjusted `p`-values across the 12 primary contrasts are reported per sensor arm (`ideal` and `p_asap7_ring`), not gated. Realistic-sensor contrasts use the same 3× ideal floor thresholds plus 95% CI as a conservative floor check (realistic sensor spread is at least as large as ideal).

| ID | Contrast (`A - B`) | Metric | Stack / Die | Floor SD (`floor-v1`) | `3 × floor` | Dry prediction |
| --- | --- | --- | --- | ---: | ---: | --- |
| `1a_g71` | `ridge_map - field_model` | `peak_err_K` | `g71` / `bot` | `0.010369` | `0.031106 K` | `ties` |
| `1a_s2` | `ridge_map - field_model` | `peak_err_K` | `s2` / `base` | `0.020778` | `0.062335 K` | `ties` |
| `1b_g71` | `ridge_map - bayes_ref` | `pow_rel` | `g71` / `bot` | `0.000555` | `0.001665` | `ties` |
| `1b_s2` | `ridge_map - bayes_ref` | `pow_rel` | `s2` / `base` | `0.000483` | `0.001449` | `ties` |
| `2_g71` | `mlp_3seed - ridge_map` | `peak_err_K` | `g71` / `bot` | `0.036873` | `0.110619 K` | `holds` (MLP worse, `> 0`) |
| `2_s2` | `mlp_3seed - ridge_map` | `peak_err_K` | `s2` / `base` | `0.085519` | `0.256558 K` | `holds` (MLP worse, `> 0`) |
| `3a_matern` | `matern_l0.2 - nominal` | `peak_err_K` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `holds` (better, `< 0`) |
| `3a_tikh` | `tikhonov_nominal - nominal` | `peak_err_K` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `holds` (better, `< 0`) |
| `3a_bc` | `bayes_carried - nominal` | `peak_err_K` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `holds` (better, `< 0`) |
| `3a_blw` | `bayes_lw_carried - nominal` | `peak_err_K` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `holds` (better, `< 0`) |
| `3b_peak` | `bayes_carried - matern_l0.2` | `peak_err_K` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `inconclusive` / tie |
| `3b_pow` | `bayes_carried - matern_l0.2` | `pow_rel` | `s4` / `mid` | — (det., 20 grp) | CI excludes 0 | `holds` (Matérn better, `> 0`) |

## 5. Gate Verdict Rule & Sanity Controls

- **PASS:** (1) all pinned input case-set SHAs match Section 2; (2) all units complete (`complete: true`) with finite primary metrics; (3) sanity controls hold on both `g71` (`bot`) and `s2` (`base`) ideal sets: `ridge_map_a10000 - ridge_map > 3 × floor` with 95% CI `> 0`, and `field_model - average < 0` with 95% CI `< 0`; (4) all 12 primary contrasts are evaluated on both `ideal` and `p_asap7_ring` arms.
- **FAIL:** any input SHA mismatch or sanity control failure.
- **INCONCLUSIVE:** any missing or incomplete unit.
- A wrong dry prediction is recorded honestly and is **not** a gate failure.

## 6. What This Gate Does Not Claim

- No claim that a placement gain is an estimator gain (Track P stays G80).
- `cva6` is at corner **FF** (`g109/record/amend/cva6.json`) and is reported separately as `unseen-design`, never pooled with TT sets.
- On `g71` and `s2`, `bayes_power` / `bayes_lw` / `bayes_ref` map power to temperature through the 10 × 10 bin operator `R` (whose bin residual is up to 2.0 K on `g71`), so temperature advantages of `ridge_map` / `field_model` over `bayes_*` partly reflect unbinned field prediction rather than power-inversion accuracy.
- On `s2`, DRAM dies (`d0`–`d7`) carry scaled nominal power and are reported per die, never primary.

## 7. Cost & Lints

- Expected host runtime: ~6–8 min (`OMP_NUM_THREADS=4`), peak RAM `< 1.7 GB`, resumable per unit (A17).
- Lints: A2 (SHA verification), A4 (one split source, paired cases), A5 (group IDs to bootstrap), A6/A7 (estimators in `bench/learned.py`, S4 contract in `unseen.py`, runner in `run.py`), A9 (thresholds pinned here and in `run.py`), A14 (append-only `runs/gated/` + `record/gated/`), A17 (atomic per-unit save + `complete` marker), A25 (every number traceable to `record/gated/result.json`), L23 (strict train-only fit, single sealed look).
