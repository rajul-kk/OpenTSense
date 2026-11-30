# G109 D4 Design Note: S2, S3, S4 Stacks

Tables first; all geometries from `gates/g93/stacks.py` (`build(name, 500)`, BEOL on). No Docker run performed; host `g71_3d` SuperLU measured for scaling.

## 1. Stack geometry, source layers, grids (`500 um`), and ASSUMED powers

| Stack | Dies (top -> bottom, thick um, `n_sub`) | Die footprint (mm / cells) | Pkg outline & `500 um` grid | PACT nodes (`sub+1`) | ASSUMED nominal power |
| --- | --- | --- | --- | --- | --- |
| **S2** `g93_s2_hbm` | `d0` (100,2), `d1`–`d7` (30,2 ×7), `base` (60,2); `10 um` ubump | `11.0×11.0` (`22×22`) | `15.0×15.0 mm`, `30×30` (`500×500 um`), `r_sink=0.5` | `52,200` (`57+1`) | **20.0 W**: `8×1.5 W` DRAM + `8.0 W` `base` |
| **S3** `g93_s3_25d` | 4 HBM cols (`hd0` 100, `hd1–7` 30, `hbase` 60; `n_sub=2`) + 1 logic die powered on `hbase`; `100 um` Si interposer (`n_sub=4`), lidless | HBM `11.0×11.0` (`22×22` ×4); logic `28.5×28.5` (`57×57`) | `53.5×29.5 mm`, `107×59` (`500×500 um`), `r_sink=0.03` | `397,719` (`62+1`) | **780.0 W**: `4×20.0 W` HBM + `700.0 W` `gh100_class` |
| **S4** `g93_s4_3tier` | `top`, `mid` (buried), `bot` (50,3 ×3); `2 um` hybrid bonds | `10.5×7.714` (`21×15`) | `30.5×30.34 mm`, `61×59` (`500.0×514.3 um`), `r_sink=0.12` | `111,569` (`30+1`) | **45.0 W**: `(20.0, 15.0, 10.0) W` top/mid/bot |

- **Source layer & BEOL (all stacks):** `die()` (`stacks.py:107-109`) sets `source_um=2, source_side="bottom"` on every die; `with_beol()` (`stacks.py:61,280-303`) places `10 um` isotropic BEOL (`k=2.0 W/(m K)`, `n_sub=1`) under each die's powered silicon (on S3, the unpowered logic column through `hd0–hd7` stays silicon). Spreader `1000 um` Cu (`n_sub=10`) + `50 um` TIM (`n_sub=3`).
- **Quoted ASSUMED power lines:**
  - `stacks.py:99`: `S2_DRAM_W = 1.5  # ASSUMED per core die: 12 W over 8 dies + 8 W base = 20 W, the low end of 20-32 W`
  - `stacks.py:210`: `dram.die_map(shape, 0.3 * S2_DRAM_W, 0.6 * S2_DRAM_W, 0.1 * S2_DRAM_W, seed=i)  # ASSUMED split`
  - `stacks.py:103-104`: `S4_TIER_W = (20.0, 15.0, 10.0)  # ASSUMED top to bottom: 45 W in total, inside the draft's 30-60 W`; `S4_TIER_UM = 50  # ASSUMED`
  - `configs/floorplans/hbm3_base.yaml:5`: `total_W: 8  # assumption: G59's base die share of a 20 W stack at full traffic`
  - `configs/floorplans/gh100_class.yaml:11`: `total_W: 700  # H100 SXM5 TDP: press figures; ... (secondary)` (block densities ASSUMED; compute `2.07 W/mm^2` from G100 W1).

## 2. Proposed real-map -> die mapping and power scaling

| Stack | Tag / role | Recommended die mapping | Scaling into stack die budget | Why (1 line) |
| --- | --- | --- | --- | --- |
| **S2** | `seen-group` / `unseen-workload` (20-prog split) | **Ibex -> `base`** (`8.0 W`); **`dram.die_map` -> `d0–d7`** (`1.5 W` × 8) | Ibex scaled to `8.0 W` (train-only median); each DRAM die `1.5 W × U[0.85, 1.15]` per case | Keeps HBM3 physically faithful while testing buried logic recovery under 8 active DRAM tiers. |
| **S3** | `seen-group` / `unseen-workload` (20-prog split) | **TPU `W1–W3` -> `gh100_class`** (`700 W` on `hbase`); **Ibex -> 4 HBM `hbase`** (`8.0 W` × 4); **`dram.die_map` -> `hd0–hd7`** | TPU resampled to `57×57`, scaled to `700 W`; 4 `hbase` get distinct segments of same Ibex prog (`8.0 W` each) | Matches 2.5D accelerator physics (high-power tensor die + laterally coupled HBM stacks) and keeps the 20-program group key. |
| **S4** | **`unseen-stack`** (held-out, all cases) | **TPU `W1–W3` -> `top`** (`20.0 W`) & **`bot`** (`10.0 W`); **Ibex -> buried `mid`** (`15.0 W`) | TPU resampled to `21×15` (`20 W` / `10 W`, independent draws); Ibex scaled to `15.0 W` on `mid` | Sandwiches the buried CPU die between two systolic tiers — cleanest unseen-stack 3D stress test. |

- **Scaling rules (mirroring `gates/g84/make_cases.py:167-174`, G109 v2):**
  - **Ibex (G81b `4×4` toggles, 20 segments/prog, pinned G84 12/4/4 split):** `P_cpu(p, s) = P_budget × (mean_dyn_W[p] / median_train_dyn_W) × (toggles[p, s] / mean_toggles[p])`, spread area-weighted over the target die footprint (train-only median per bar 2).
  - **TPU (G100 `tpu-800/maps.npz`, `32×32` `W1/W2/W3`, sums `0.0197/0.0176/0.0129 W`):** area-weighted resample onto the die footprint, scaled to `P_budget × (W.sum() / W1.sum()) × U[0.9, 1.1]` (`W2/W1 = 0.893`, `W3/W1 = 0.656`).

## 3. Linear operator `R` cost per stack

G84 captures PACT's `A` once (`run_pact(..., capture=True)`), factors once with `sla.splu(A, **SUPERLU)`, then solves `D × 100` bin RHS + `400` case RHS in batches of 100 (`make_cases.py:92-111,180-187`). **Host solve check:** `PACT_SRC` is unset on host (PACT lives at `/opt/pact/src` in the OpenTSense image, `thermal/run.py:3,22`) and `gates/g93/runs/` stores no `pact.A.npz` for S2/S3/S4. Capturing `A` therefore needs one Docker/Kaggle run; per hard limits and ponytail we do not run Docker or duplicate PACT's solver (`stack_probe.py` omitted). Costs below combine G93's recorded PACT solves with a host SuperLU measurement on `g71_3d`'s captured `pact.A.npz`.

| Stack | PACT `N` | 1× PACT solve (G93 record) | Host `splu` factor / peak RAM | Bin + case RHS (`10×10`/die) | Projected total build (`R` + 400 cases) & `R` size |
| --- | --- | --- | --- | --- | --- |
| **`g71_3d`** *(host meas.)* | `118,800` | — (`pact.A.npz` saved in G71) | **`64.6 s` / `1.39 GB`** (`nnz=816k`) | `200 + 400 = 600` (`63 ms/RHS`) | **`~102 s`, `1.39 GB`** (measured: `6.28 s / 100 RHS`); `R` `5.8 MB` |
| **S2** | `52,200` | `10.0 s` img (`floor_image/s2_x1_pact.json`); `24.4 s`, `0.48 GB` Kaggle (`size_probe_kaggle_beol.jsonl`) | `~15–25 s` / `~0.5–0.7 GB` *(proj.)* | `900 + 400 = 1,300` (`~25–30 ms/RHS`) | **`~1 min`, `<1 GB`** (fits host after 1× Docker capture); `R` `29 MB` (`16 MB` die-only) |
| **S3** | `397,719` | `817.1 s`, **`8.29 GB`** Kaggle (`size_probe_kaggle_beol.jsonl`; OOM at `2.53 GB` in `size_probe.jsonl`) | **Exceeds 3 GB host cap** (`~8.3 GB`, Kaggle only) | Naive `900+400=1,300`; per-rect `3,700+400`; **reduced `196+400=596`** (`~0.4 s/RHS`) | Naive `~23 min` (`205 MB`); per-rect `~41 min` (`841 MB`); **reduced `~18 min`, `~8.3 GB`, `R` `16 MB`** (`observe`) |
| **S4** | `111,569` | `34.2 s`, `1.10 GB` no-BEOL (`size_probe_lid.jsonl`); `79.0 s/solve` BEOL Kaggle (`s4_pact.json`) | `~60 s` / `~1.3–1.4 GB` *(proj. ≈ `g71_3d`)* | `300 + 400 = 700` (`~60 ms/RHS`) | **`~105 s`, `~1.4 GB`** (fits host after 1× Docker capture); `R` `13 MB` (`1.1 MB` die-only) |

## 4. Grid and bin choices to fix before any case file (A22)

1. **Powered-silicon masks only:** `46%` (S2), `69%` (S3 `hd*`), and `91%` (S4) of package cells are air/mould. Restrict bins, sensor placement, and `response.build(..., observe=powered_mask)` strictly to powered silicon rectangles — never package outlines.
2. **Non-divisible die grids vs `10×10` bins & `4×4` Ibex:** At `500 um`, die cell counts are `22×22` (S2/HBM), `57×57` (S3 logic), and `21×15` (S4, non-square `dy=514.3 um`). None divides by 10 or 4. Keep G93's `500 um` grid (zero operator drift) and use exact area-weighted rectangular resampling + `np.array_split` bin edges instead of `reshape`/`kron`.
3. **S3 bin & sensor budget:** Fix whether S3 uses **hierarchical bins** (`10×10` on `gh100_class` + `4×4` per `hbase` + `1` per DRAM die = `196` bins, `R` = `16 MB` float32 with `observe`) vs uniform `10×10` per rectangle (`3,700` bins), and fix sensors per powered rectangle (e.g. `8` logic + `2`/each `hbase` + `1`/top `hd0` column = `20` vs `8/die`).
4. **Linearisation temperature:** Fix `T_ref_K = 358.15` (`85 C`, `run.stack_at`, matching `gates/g93/dry/floor.py:69` and `LEAK_T_REF_K`) with linear superposition (no leakage loop) before capturing `pact.A.npz`; record `T_ref_K` in case JSON.
5. **Operator capture & provenance (A18/A19):** Capture `pact.A.npz` once per stack in the pinned OpenTSense image (S2/S4 Docker or Kaggle; S3 Kaggle `>=16 GB`), store under each stack's operator dir, and pin its SHA-256 in `inputs_sha256`.
