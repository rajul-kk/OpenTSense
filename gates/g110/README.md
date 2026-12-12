# G110 (`F43`): Learned vs Classical Estimators on Benchmark v2 — **PASS**

- **Date:** 24 Nov 2026
- **Verdict:** **PASS** (`complete: true`, all 8 pinned CaseSet SHAs verified, all 4 sanity controls pass, all 12 primary contrasts evaluated on both `ideal` and `p_asap7_ring` arms)
- **Registration:** [registration.md](registration.md) (queued `#397` before the single sealed run)
- **Record:** [record/gated/result.json](record/gated/result.json), [record/gated/manifest.json](record/gated/manifest.json)
- **Cost:** `2098.99 s` wall (27 units; includes a 21.7 min system-sleep/throttle pause during `g71_p_ihp_ring`, all other seen-stack units `22–72 s`, S4 units `0.3–0.5 s`), `2.304 GB` peak RSS (`OMP_NUM_THREADS=4`).

## 1. Sanity Controls (Ideal Primary Sets)

| Stack / Die | Control | Diff | 95% CI | `3 × floor` | Pass |
| --- | --- | ---: | --- | ---: | --- |
| `g71` / `bot` | `ridge_map_a10000 - ridge_map` (`peak_err_K`) | `+3.0240 K` | `[+2.3446, +3.7035]` | `0.0573 K` | PASS |
| `g71` / `bot` | `field_model - average` (`peak_err_K`) | `-4.3662 K` | `[-5.3179, -3.4145]` | `< 0` | PASS |
| `s2` / `base` | `ridge_map_a10000 - ridge_map` (`peak_err_K`) | `+2.3393 K` | `[+0.7850, +4.4262]` | `0.6366 K` | PASS |
| `s2` / `base` | `field_model - average` (`peak_err_K`) | `-2.5307 K` | `[-4.7887, -0.6990]` | `< 0` | PASS |

## 2. Primary Contrasts (Paired Group-Bootstrap, 10,000 Resamples)

Negative `diff` favours the first estimator (`A - B`). `holds`: $|\text{diff}| \ge 3\times\text{floor\_sd}$ and 95% CI excludes 0 (S4: 95% CI excludes 0 over 20 groups); `ties`: $|\text{diff}| < 3\times\text{floor\_sd}$; else `inconclusive`. `p_holm` is reported, not gated.

### 2a. Ideal Sensors (`runs/gated/{g71,s2,s4}.npz`, $\sigma = 0.1\text{ K}$)

| ID | Contrast (`A - B`) | Stack / Die | Metric | Diff | 95% CI | `p_holm` | Verdict | Dry prediction |
| --- | --- | --- | --- | ---: | --- | ---: | --- | --- |
| `1a_g71` | `ridge_map - field_model` | `g71` / `bot` | `peak_err_K` | `+0.0111` | `[-0.0070, +0.0291]` | `0.9704` | **ties** | ties (matched) |
| `1a_s2` | `ridge_map - field_model` | `s2` / `base` | `peak_err_K` | `-0.0233` | `[-0.0716, +0.0203]` | `1.0000` | **ties** | ties (matched) |
| `1b_g71` | `ridge_map - bayes_ref` | `g71` / `bot` | `pow_rel` | `-0.0074` | `[-0.0140, -0.0019]` | `0.0000` | **holds** | ties (wrong: ridge slightly better) |
| `1b_s2` | `ridge_map - bayes_ref` | `s2` / `base` | `pow_rel` | `-0.0029` | `[-0.0054, -0.0007]` | `0.0000` | **holds** | ties (wrong: ridge slightly better) |
| `2_g71` | `mlp_3seed - ridge_map` | `g71` / `bot` | `peak_err_K` | `+0.0070` | `[-0.0214, +0.0453]` | `1.0000` | **ties** | holds `>0` (wrong: tied on full train) |
| `2_s2` | `mlp_3seed - ridge_map` | `s2` / `base` | `peak_err_K` | `-0.0068` | `[-0.2435, +0.1579]` | `1.0000` | **ties** | holds `>0` (wrong: tied on full train) |
| `3a_matern` | `matern_l0.2 - nominal` | `s4` / `mid` | `peak_err_K` | `-2.4497` | `[-3.1093, -1.9123]` | `0.0000` | **holds** | holds `<0` (matched) |
| `3a_tikh` | `tikhonov_nominal - nominal` | `s4` / `mid` | `peak_err_K` | `-1.5734` | `[-2.2141, -1.0473]` | `0.0000` | **holds** | holds `<0` (matched) |
| `3a_bc` | `bayes_carried - nominal` | `s4` / `mid` | `peak_err_K` | `-2.7196` | `[-3.3451, -2.2012]` | `0.0000` | **holds** | holds `<0` (matched) |
| `3a_blw` | `bayes_lw_carried - nominal` | `s4` / `mid` | `peak_err_K` | `-2.7103` | `[-3.3253, -2.1933]` | `0.0000` | **holds** | holds `<0` (matched) |
| `3b_peak` | `bayes_carried - matern_l0.2` | `s4` / `mid` | `peak_err_K` | `-0.2699` | `[-0.5051, -0.0595]` | `0.0530` | **holds** | inconclusive (wrong: carried better on ideal) |
| `3b_pow` | `bayes_carried - matern_l0.2` | `s4` / `mid` | `pow_rel` | `+0.0896` | `[+0.0701, +0.1191]` | `0.0000` | **holds** | holds `>0` (matched: Matérn better) |

### 2b. Realistic Sensors (`runs/amend/*_p_asap7_ring.npz`, G106 Regulated Ring Oscillator)

| ID | Contrast (`A - B`) | Stack / Die | Metric | Diff | 95% CI | `p_holm` | Verdict |
| --- | --- | --- | --- | ---: | --- | ---: | --- |
| `1a_g71` | `ridge_map - field_model` | `g71` / `bot` | `peak_err_K` | `-0.1194` | `[-0.1669, -0.0580]` | `0.0000` | **holds** (ridge better) |
| `1a_s2` | `ridge_map - field_model` | `s2` / `base` | `peak_err_K` | `+0.0681` | `[-0.1768, +0.2899]` | `1.0000` | **inconclusive** |
| `1b_g71` | `ridge_map - bayes_ref` | `g71` / `bot` | `pow_rel` | `-0.0464` | `[-0.1153, +0.0047]` | `0.3726` | **inconclusive** |
| `1b_s2` | `ridge_map - bayes_ref` | `s2` / `base` | `pow_rel` | `-0.0030` | `[-0.0043, -0.0015]` | `0.0000` | **holds** (ridge better) |
| `2_g71` | `mlp_3seed - ridge_map` | `g71` / `bot` | `peak_err_K` | `+0.0516` | `[+0.0055, +0.1284]` | `0.0352` | **ties** (inside `3 × floor`) |
| `2_s2` | `mlp_3seed - ridge_map` | `s2` / `base` | `peak_err_K` | `-0.0328` | `[-0.2681, +0.1393]` | `1.0000` | **ties** |
| `3a_matern` | `matern_l0.2 - nominal` | `s4` / `mid` | `peak_err_K` | `-2.4350` | `[-3.0820, -1.9001]` | `0.0000` | **holds** |
| `3a_tikh` | `tikhonov_nominal - nominal` | `s4` / `mid` | `peak_err_K` | `-1.7105` | `[-2.3308, -1.2001]` | `0.0000` | **holds** |
| `3a_bc` | `bayes_carried - nominal` | `s4` / `mid` | `peak_err_K` | `-2.2866` | `[-2.9432, -1.7398]` | `0.0000` | **holds** |
| `3a_blw` | `bayes_lw_carried - nominal` | `s4` / `mid` | `peak_err_K` | `-2.2809` | `[-2.9386, -1.7332]` | `0.0000` | **holds** |
| `3b_peak` | `bayes_carried - matern_l0.2` | `s4` / `mid` | `peak_err_K` | `+0.1484` | `[+0.1144, +0.1806]` | `0.0000` | **holds** (Matérn better!) |
| `3b_pow` | `bayes_carried - matern_l0.2` | `s4` / `mid` | `pow_rel` | `+0.1071` | `[+0.0899, +0.1334]` | `0.0000` | **holds** (Matérn better!) |

## 3. Primary Die Scores (Mean over Groups of Group Median: `peak_err_K` / `pow_rel`)

| Estimator | `g71` `bot` (ideal) | `s2` `base` (ideal) | `g71` `bot` (`p_asap7_ring`) | `s2` `base` (`p_asap7_ring`) |
| --- | ---: | ---: | ---: | ---: |
| `average` | `4.4985 K / 0.1715` | `2.9423 K / 0.1769` | `4.4985 K / 0.1715` | `2.9423 K / 0.1769` |
| `field_model` | `0.1323 K / —` | `0.4116 K / —` | `0.2556 K / —` | `0.3591 K / —` |
| `bayes_power` | `0.7023 K / 0.3699` | `1.0918 K / 0.0533` | `1.2025 K / 0.1895` | `1.1387 K / 0.0558` |
| `bayes_lw` | `0.6755 K / 0.3111` | `1.1173 K / 0.0519` | `1.1811 K / 0.1889` | `1.1459 K / 0.0556` |
| `bayes_ref` | `2.0804 K / 0.0878` | `0.6136 K / 0.0402` | `2.2918 K / 0.1344` | `0.8300 K / 0.0410` |
| `ridge_map` | `0.1434 K / 0.0804` | `0.3883 K / 0.0373` | `0.1361 K / 0.0880` | `0.4272 K / 0.0380` |
| `mlp_3seed` | `0.1504 K / 0.0896` | `0.3815 K / 0.0415` | `0.1877 K / 0.0949` | `0.3944 K / 0.0432` |
| `ridge_map_a10000` (ctrl) | `3.1674 K / 0.1706` | `2.7276 K / 0.1627` | `3.1778 K / 0.1706` | `2.7339 K / 0.1627` |

- **Coincidence check (`ridge_map` vs `field_model`):** median `|Δpeak|` is `0.0474 K` on `g71 bot` and `0.0830 K` on `s2 base` (both `> 0.01 K`, no coincidence).
- **Unseen stack `s4` `mid` (`peak_err_K` / `rmse_K` / `pow_rel`, 20 groups, learners N/A):**
  - **Ideal:** `nominal` `3.1333 / 3.6618 / 0.6082`; `matern_l0.2` `0.6836 / 2.0876 / 0.3722`; `tikhonov_nominal` `1.5599 / 2.7220 / 0.5736`; `bayes_carried` `0.4137 / 1.7081 / 0.4618`; `bayes_lw_carried` `0.4230 / 1.6963 / 0.4599`.
  - **`p_asap7_ring`:** `nominal` `3.1333 / 3.6618 / 0.6082`; `matern_l0.2` `0.6983 / 2.2211 / 0.4377`; `tikhonov_nominal` `1.4228 / 2.8212 / 0.5744`; `bayes_carried` `0.8467 / 2.1812 / 0.5448`; `bayes_lw_carried` `0.8524 / 2.1842 / 0.5466`.

## 4. Reported Extensions (`cva6`, `g71_swapped`) & Sensor Variant Sweep

- **D7 swapped stack (`g71_swapped`, Ibex on `top`, TPU on buried `bot`):** Consistent with G73's depth-vs-power hypothesis (exploratory; one stack). Putting the high-power TPU on buried `bot` flips power recovery completely: `bayes_power` now **beats** the die average on buried `bot` (`0.0872` vs `0.1255`) while **losing** badly on top `top` (`0.6275` vs `0.1715`); `ridge_map` / `bayes_ref` reach `0.0082 / 0.0132` on buried TPU vs `0.1007 / 0.1223` on top Ibex (peak on buried `bot`: `ridge_map 0.0840 K`, `field_model 0.0933 K`, `mlp_3seed 0.1487 K` vs `average 9.7639 K`).
- **Unseen design (`cva6`, corner **FF**, 60 test cases / 3 groups, predicted from `g71` train fits):** Buried `bot` power error rises close to the die average (`average 0.6669`, `bayes_power 0.7047`, `ridge_map 0.5710`, `bayes_ref 0.5735`, `mlp_3seed 0.5903`), while buried peak error stays low (`field_model 0.1266 K`, `mlp_3seed 0.1394 K`, `ridge_map 0.2849 K` vs `average 4.7909 K`). On `top`, linear maps degrade (`field_model 3.7416 K`, `ridge_map 3.7176 K` vs `mlp_3seed 1.1224 K`, `average 6.1136 K`) under the changed buried spatial pattern.
- **Sensor layout & circuit sweep (primary die `peak_err_K / pow_rel`, full numbers in `record/gated/result.json`):**
  - **Layouts (`u4` / `u16` / `nobur8` / `keepout8`):** `g71 bot` `field_model` `0.365 / 0.231 / 0.348 / 0.314 K`, `ridge_map` `0.457/0.114`, `0.200/0.067`, `0.365/0.120`, `0.293/0.098`; `s2 base` `field_model` `0.216 / 0.064 / 0.581 K`, `ridge_map` `0.278/0.075`, `0.096/0.025`, `0.637/0.074`; `s4 mid` `matern_l0.2` `0.988/0.465` (`u4`), `0.288/0.307` (`u16`), `1.522/0.559` (`nobur8`).
  - **Harsher G106 circuit profiles (`p_ihp_ring`, `p_ihp_dvbe_1pt`, `p_ihp_dvbe_2pt`):** On single-chip (`CHIP_SEED = 1`) `g71` and `s2`, `field_model` degrades severely with systematic corner offsets (`7.568 / 2.061 / 1.191 K` on `g71`; `12.227 / 3.392 / 0.999 K` on `s2`), whereas `ridge_map` stays `0.139–0.145 K` (`g71`) and `0.349–0.409 K` (`s2`). **Exploratory caveat:** because each G109 circuit variant samples one chip (`CHIP_SEED = 1`) shared by `train` and `test`, `ridge_map` and `mlp` absorb that chip's fixed offset/gain (in-situ per-chip calibration); cross-chip generalisation without per-chip calibration is not tested here. On zero-train `s4`, uncalibrated `p_ihp_ring` (FF corner, total σ `3.93 K` from `variants.json` `noise_K`) defeats the other zero-train estimators (`7.529–8.127 K`) while `nominal` scores `3.133 K`.

## 5. Takeaways

1. **On seen stacks with ideal sensors,** linear `ridge_map` matches `field_model` on buried peak temperature (`ties`), edges out `bayes_ref` on buried power (`holds` by `0.003–0.007`), and ties 3-seed `mlp` on test on the ideal arm (the dry-CV prediction that MLP was worse did not hold; one untested explanation is the 25% larger training set, and with 4 test groups the gate cannot separate it from chance). On the `p_asap7_ring` arm `2_g71`'s interval excludes 0 with MLP worse (`+0.0516`) but inside `3 × floor`, so it is scored a tie. MLP adds no gain over linear ridge in either arm.
2. **Referencing `bayes_power` to training mean readings (`bayes_ref`)** cuts buried `g71` power error from `0.3699` to `0.0878`, confirming G77b's bin-bias diagnosis; `bayes_ref`'s temperature (`2.08 K`) still carries `R`'s 10×10 bin residual.
3. **On an unseen stack (`S4`),** fixed-dimension learners cannot run; the training-free `matern_l0.2` prior cuts peak error ~4.5× vs `nominal`, beats `bayes_carried` on power in both arms (`0.372` vs `0.462` ideal; `0.438` vs `0.545` ring), and beats `bayes_carried` on **both** peak and power under realistic `p_asap7_ring` sensors (`0.698 K` vs `0.847 K`).
4. **D7 `g71_swapped`** is consistent with G73's power-variance identifiability hypothesis on benchmark estimators (one swapped stack; no contrast was registered for it).

## Amendment, 24 Nov 2026 (devloop review, after the run)

One independent review (code-review, 24 Nov; the planned second review did not run) found two gaps in `run.py` that the run did not hit. The verdict is unchanged.

- `run.py` pins and checks only the 8 primary/extension CaseSet SHAs, while registration §2 says every listed set is checked. Checked after the run: each of the 22 amendment-variant units in `runs/gated/units/*.json` has a `case_set.sha256` (computed by `CaseSet.sha256()` from the loaded arrays, `run.py:294`) equal to its pin in `../g109/record/amend/variants.json` (22 of 22 match).
- `complete` is hard-coded to `true` and non-finite values would be written as `null`. Checked after the run: every primary contrast `diff` in `result.json` is finite on both arms. The `null` entries are `pow_rel`/`total_rel` of `field_model` only, which returns no power (`opentsense/bench/estimators.py`, `"P": None`), plus `floor_sd` for the deterministic S4 contrasts (3a/3b), as registered.
- The run was not resumed: `runs/gated/run.log` has 27 unit lines, one per unit, and no cached-unit line. So the resume path that could re-score the g71 test split did not run.
- Changes from the draft and where they are stated: the `p_asap7_ring` arm reuses the ideal-sensor floor SDs (`registration.md` §4, before the run); the sweep runs the 7 core estimators with `mlp` meaning the single seed-0 MLP (`registration.md` §3 lists `mlp`, not `mlp_3seed`; the seed is not spelled out there); the draft's wrong-die prior control is not among the 4 registered sanity controls (§5), so it was not run on test.
- Claim fixes made in this amendment: unit count 26 → 27; the s4 `p_ihp_ring` range; the `3.93 K` value is a total σ, not an offset; the MLP explanation and the D7 statements are marked as untested.

_Wording edit (9 Dec 2026, after the run): internal process notes removed from the draft and from a comment in `unseen.py`. No code logic changed; the bytes the pins and records hold are in git history._
