# F48: cross-corner sensors (Bar 1 PASS; Bar 2 PASS on tt/ss, FAIL on ff; 19 Dec 2026)

**Question.** G109 and G110 trained and scored learned maps on the same sensor chip and process corner (in-place
calibration). Does the learned advantage over `field_model` survive on an unseen process corner (`loco`), and how much
RMSE does leaving out a corner cost relative to in-place calibration (`matched`)?

**Verdict (registered seed `48`, G109 g71 `test` split, primary profile `ihp_ring`, `record/v1/result.json`):**
- **Bar 1 (Primary — `loco` best learned minus `loco` `field_model < 0` on `ss` and `ff`):** **PASS** (`ss`: `-1.190 K`; `ff`: `-3.882 K`; `tt` reported only: `-0.117 K`).
- **Bar 2 (Secondary — `loco` best learned minus `matched` best learned `<= 0.25 K` per corner):** **PASS** on `tt` (`+0.149 K`) and `ss` (`+0.131 K`); **FAIL** on `ff` (`+0.552 K`, predicted on extrapolation to the extreme `-7.04 K` corner).
- **Validity:** `0` invalid reasons (parent SHA-256 matched `PINNED_SHAS`; all 420 rows finite; `wall_s = 2923.1 s`).

## Verdict table (`ihp_ring`, buried-die `rmse_K`, `mean_group_median`, tag `all`)

| Held-out corner | Bar 1 (`loco` best learned - `field_model`) | Bar 1 verdict | Bar 2 (`loco` - `matched` best learned) | Bar 2 verdict (`<= 0.25 K`) |
|---|---:|---|---:|---|
| `tt` | `-0.117 K` | reported only | `+0.149 K` | **PASS** |
| `ss` | **`-1.190 K`** | **PASS** | `+0.131 K` | **PASS** |
| `ff` | **`-3.882 K`** | **PASS** | **`+0.552 K`** | **FAIL** (predicted) |

## Per-estimator test RMSE (K, `record/v1/result.json`, `tag = "all"`)

| Profile | Held out | Arm | `field_model` | `ridge_map` | `mlp` | `bayes_ref` |
|---|---|---|---:|---:|---:|---:|
| `ihp_ring` | `tt` | `matched` / `loco` / `loco_trim` | `0.104` / `0.375` / `0.357` | `0.109` / `0.502` / `3.709` | `0.137` / `0.258` / `3.730` | `0.474` / `2.759` / `4.012` |
| `ihp_ring` | `ss` | `matched` / `loco` / `loco_trim` | `1.380` / `1.436` / `4.198` | `0.115` / `0.246` / `2.756` | `0.133` / `0.249` / `2.677` | `0.541` / `0.868` / `2.355` |
| `ihp_ring` | `ff` | `matched` / `loco` / `loco_trim` | `3.961` / `4.535` / `3.934` | `0.101` / `0.653` / `4.962` | `0.126` / `1.513` / `4.529` | `0.515` / `3.982` / `1.924` |
| `asap7_ring` | `tt` | `matched` / `loco` / `loco_trim` | `0.103` / `0.193` / `0.200` | `0.100` / `0.126` / `0.289` | `0.139` / `0.132` / `0.349` | `0.477` / `0.535` / `0.574` |
| `asap7_ring` | `ss` | `matched` / `loco` / `loco_trim` | `0.677` / `0.854` / `0.972` | `0.117` / `0.449` / `0.665` | `0.134` / `0.697` / `1.042` | `0.521` / `1.061` / `1.263` |
| `asap7_ring` | `ff` | `matched` / `loco` / `loco_trim` | `0.207` / `0.232` / `0.619` | `0.106` / `0.151` / `0.250` | `0.130` / `0.147` / `0.659` | `0.500` / `0.646` / `1.248` |

## What it shows and caveats

- Learned maps keep a large advantage over `field_model` on unseen corners (`-1.19 K` on `ss`, `-3.88 K` on `ff`, and
  `-0.12 K` even on `tt`), and interpolating inside the training corners (`ss`) costs only `+0.131 K`.
- Extrapolating outside the training corners (`ff`, `-7.04 K` offset) costs `+0.552 K` relative to in-place
  calibration, confirming that G109/G110's matched setup hid real corner-extrapolation error.
- Ambient one-point trimming (`loco_trim`) degrades learned maps across every corner (`2.68` to `4.96 K` on `ihp_ring`).
- Caveats: G106 models process corners without within-die mismatch; one registered seed (`48`); G110 previously scored
  these test-split thermal fields under in-place calibration only. Registration: `registration.md`; runner: `run.py`.
