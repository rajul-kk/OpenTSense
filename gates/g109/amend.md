# G109 Amendment (Parts A, B, C, D7): Complete Benchmark v2 Extensions

Dated amendment (24 Nov 2026) to [registration.md](registration.md) before the 15 Jan 2027 freeze. Records are in `record/amend/{cva6,g71_swapped,variants}.json`; bulky `.npz` sets live in `runs/amend/`.

## Part A (`cva6` `unseen-design`, D3) & Part D7 (`g71_swapped`, B1)

Built by [amend_cases.py](amend_cases.py) on the frozen `g71_3d` PACT operator (`70.13 s`, `1.484 GB` peak RSS; `ruff` clean; `pytest -q tests/test_g109_amend.py tests/test_g109_variants.py tests/test_g109_cases.py` -> `18 passed`).

| Set | Role / Tag | Cases (`train/cal/test`) | Peak rise K (`top` / `bot`) | CaseSet SHA-256 | Integrity bars |
| --- | --- | --- | --- | --- | --- |
| `cva6.npz` | `unseen-design` (`cva6` k0–k2, **corner FF**) | `60` (`0/0/60`) | `42.99–67.25` / `35.77–55.14` | `68fe61519c76…` | G75 tile totals `<= 5.3e-5` (`< 1e-3`); all test / `unseen-design`; `corner = FF`; plumbing `0.0050 K` (`<= 0.01 K`) — **PASS** |
| `g71_swapped.npz` | D7 swapped dies (Ibex on `top`, TPU W1–W3 on buried `bot`) | `400` (`240/80/80`) | `25.25–55.10` / `55.34–96.80` | `794ea0ab7321…` | `check.py` bars 1, 2, 4 (`inputs_are_the_inventory`, `split_pinned_train_norm`, `plumbing = 0.0050 K`) — **PASS** |

- **Corner & scale (D3):** `cva6` maps come from G75's FF power reports (`gates/g75/runs/main/power/cva6_{k0,k1,k2}.txt` + `_build/g52/asap7-cva6/inst_loc.csv`); corner `"FF"` is recorded in `record/amend/cva6.json` and never compared directly with TT designs. Block powers keep G71's absolute budgets (`1.0719 W` CPU / `6.9360 W` TPU + `0.4 W` dark) to match G84's thermal regime.
- **Swapped-stack check (D7):** Putting the `6.94 W` TPU on buried `bot` raises `bot` peak to `55.3–96.8 K` above `top`'s `25.3–55.1 K`, separating die depth from die power for G73's DFS ranking.

## Parts B & C: Sensor-Variant Case Sets (D6 Layouts & G106 Circuit Profiles)

Built by [variants.py](variants.py) from the three frozen gated parents (`runs/gated/{g71,s2,s4}.npz`) into `runs/amend/` (`25` `.npz` files + `variants.json` + `variants.log`). Every variant keeps all non-sensor arrays (`T`, `P`, `R`, `split`, `group`, `tag`, `dies`, `buried`, `cell_um`, `stack_id`, `tpu_workload`) byte-identical to its parent (`25/25` PASS).

- **`u8` sensors == parent `sensors`:** `g71: True`, `s2: True`, `s4: True`.
- **Runtime & peak RAM (`OMP_NUM_THREADS=4`):** `13.82 s`, `0.154 GB` peak RSS.

| Stack | Variant | Sensors | `noise_K` (K) | Corner | CaseSet SHA-256 prefix |
| --- | --- | ---: | ---: | --- | --- |
| `g71` | `u4` | 8 | 0.1000 | — | `47e3453f79cf` |
| `g71` | `u8` | 16 | 0.1000 | — | `c3d303a9de99` |
| `g71` | `u16` | 32 | 0.1000 | — | `7b0aafbb07c4` |
| `g71` | `nobur8` | 8 | 0.1000 | — | `d15375556e5a` |
| `g71` | `keepout8` | 16 | 0.1000 | — | `77c5b2821a2c` |
| `g71` | `p_asap7_ring` | 16 | 0.5543 | `ff` | `bf5988e634b6` |
| `g71` | `p_ihp_ring` | 16 | 4.0801 | `ff` | `5aa512f49d90` |
| `g71` | `p_ihp_dvbe_1pt` | 16 | 1.7081 | `ss` | `1371ee542e5b` |
| `g71` | `p_ihp_dvbe_2pt` | 16 | 0.6055 | `ss` | `f56695c25b61` |
| `s2` | `u4` | 36 | 0.1000 | — | `b72e04aca8c9` |
| `s2` | `u8` | 72 | 0.1000 | — | `ecacb64d21a7` |
| `s2` | `u16` | 144 | 0.1000 | — | `77488d6b899a` |
| `s2` | `nobur8` | 8 | 0.1000 | — | `46497632f860` |
| `s2` | `p_asap7_ring` | 72 | 0.6390 | `ff` | `177edcd49f03` |
| `s2` | `p_ihp_ring` | 72 | 4.5726 | `ff` | `48bcb354be45` |
| `s2` | `p_ihp_dvbe_1pt` | 72 | 1.8958 | `ss` | `d11083aa8a0c` |
| `s2` | `p_ihp_dvbe_2pt` | 72 | 0.5929 | `ss` | `d4fd8316adda` |
| `s4` | `u4` | 12 | 0.1000 | — | `1d582be74001` |
| `s4` | `u8` | 24 | 0.1000 | — | `fa74859e2b8f` |
| `s4` | `u16` | 48 | 0.1000 | — | `6f13eaf871e5` |
| `s4` | `nobur8` | 8 | 0.1000 | — | `be2b8c6ea714` |
| `s4` | `p_asap7_ring` | 24 | 0.5226 | `ff` | `6f4fa16dce2f` |
| `s4` | `p_ihp_ring` | 24 | 3.9301 | `ff` | `208b29aeb4ce` |
| `s4` | `p_ihp_dvbe_1pt` | 24 | 1.6539 | `ss` | `029b38b15c96` |
| `s4` | `p_ihp_dvbe_2pt` | 24 | 0.6157 | `ss` | `1bdb6ddf6eb9` |

## Skipped Profiles & `readings.py` Limitations

- **Skipped profiles:** `asap7_ring/core_g97` and `asap7_ring/core_scaled` (`gates/g106/run.py:133-134`) require G97 PDN voltage-squeeze maps that exist only for G71's active block, not S2 or S4. All four regulated/trim-only profiles from `g106.run.profiles()` are built across all three stacks (preserving G106's shared `"ihp_dvbe"` generator across `1pt`/`2pt`).
- **`opentsense/bench/readings.py` (SHA-pinned, read-only):** `variants.py` calls `readings.read_circuit` directly on `g71`, and runs the identical `sensor.chip_rng` / `sensor_circuit.draw_corner` / `sensor_circuit.read` / `profile.total_sigma` path on `s2` and `s4` because:
  1. `readings.ambient_K` (`readings.py:18-19`) loads `configs/stacks/{stack_id}.yaml`, which does not exist for G93's code-built stacks (`ambient_K = 300.0`, `gates/g93/stacks.py:120`).
  2. `readings.read_circuit` (`readings.py:43,49`) evaluates `profile.total_sigma(T[cs.idx("train")])`, which returns `NaN` on zero-train `s4`. For `s4`, `noise_K` is evaluated at the public G93 nominal temperatures from `runs/op-s4/ref.npz` cropped to powered silicon (preserving sealing: zero S4 case temperatures in `noise_K`).

## Lints Checked

- **A2:** every input (G75 `cva6` reports + `inst_loc.csv`, G100 TPU maps, G109 TT activity, G106 `derive.json`, frozen gated parents) is SHA-pinned; `cva6` tile totals verified within `1e-3` of G75's record (`<= 5.3e-5`).
- **A4 / L23:** `cva6` is `0/0/60` all `test` (`unseen-design`); `g71_swapped` uses G84's pinned 12/4/4 split and train-only median normalisation; S4 `noise_K` uses zero S4 test cases.
- **A15:** `u8 == parent.sensors` verified on all three stacks; non-sensor arrays verified byte-identical on `25/25` variants.
- **A25:** all SHAs, totals, and costs cite `record/amend/{cva6,g71_swapped,variants}.json`.
