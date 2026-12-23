# F50b: Real Clock Gating on the Ibex Die and G110's Estimators — **PASS**

- **Date:** 28 Nov 2026
- **Verdict:** **PASS**. `failed_control: null`, `control_pass: true`. On both stacks, real clock gating changes the
  test peak error of `ridge_map` and `field_model` by at most 0.005 K, far inside the +0.03 K bar.
- **Registration:** [registration.md](registration.md), queued `#460` with the sealed scorer `run.py` and its test.
  `registration.md` and `run.py` on disk equal the queued blobs (`00c31aa2…`, `3e29e9a6…`), so the run used the
  registered code.
- **Record:** [record/gated/result.json](record/gated/result.json.gz) (sha256 `aa5be9d7…`),
  [record/gated/manifest.json](record/gated/manifest.json).
- **Run:** `python gates/f50/real/run.py test gates/f50/real/runs/gated gates/f50/real/record/gated` under a
  medium slot (2.5 GB); `rc=0`, 609.7 s, 2.102 GB peak (`wall_s`, `peak_rss_GB`). Before it, the sealed capture
  ran once: 4 test programs × 20 windows, each with 56,289 annotated pins.

All numbers come from `record/gated/result.json`. The statistic follows part (a): the mean over the 4 test programs
of each program's median error on the primary die (`bot` on g71, `base` on S2), paired by program. The 95% CI comes
from a group bootstrap (10,000 resamples, seed 0) (`contrasts`).

## 1. Controls

| Control (registration §4) | Result |
|---|---|
| 1. Capture: sealed inputs equal traincal's; RESULT lines equal G109's; (program, window) keys one for one; every report complete with 56,289 annotated pins | passed: `capture.sh` and `check_power.py` at capture, then `run.py` `check_pinned` and `check_capture` before scoring (`failed_control: null`) |
| 2. Alignment: part (a)'s flop and tree ratios, the train/cal windows, and the train-median real level 0.5946732950077516 | passed (`budget_scale.real_budget` = 0.5946732950077516) |
| 3. Scoring: the `ungated` arm equals G110's record within 1e-6 (4 estimators × peak and power × 2 stacks) | 16 of 16 match (`control`) |

## 2. Registered bar: `real - ungated` test peak error ≤ +0.03 K

| Stack / die | Estimator | Diff (K) | 95% CI | Met |
|---|---|---:|---|---|
| g71 / bot | `ridge_map` | −0.0018 | [−0.0129, +0.0067] | yes |
| g71 / bot | `field_model` | −0.0027 | [−0.0066, +0.0012] | yes |
| S2 / base | `ridge_map` | −0.0041 | [−0.0442, +0.0287] | yes |
| S2 / base | `field_model` | −0.0002 | [−0.0202, +0.0206] | yes |

At G84's fixed CPU budget, replacing ungated power levels with real clock-gated ones does not move the two
estimators' buried peak error.

**Scope (registration, A27).** With a fixed CPU budget, the uniform part of the real power level cancels. So `real`
tests only the relative spread of power between programs. The spatial shape stays G109's ungated map
(`timeline.csv`); only each program's mean dyn_W comes from the gated layout. Absolute watts enter only in
`real_budget` (§3).

## 3. Reported, not gated

**Power level.** Real gated power over ungated power, window median per program: matmult-int 0.586, md5sum 0.668,
nsichneu 0.548, qrduino 0.604 (`test_levels.<p>.real_over_ungated`). The arm scaling uses window means instead
(`ratios.real`: 0.583, 0.633, 0.548, 0.607). In every one of the 80 test windows, the real level lies inside
part (a)'s [tree, ungated] bracket (`landing_counts`: 20 of 20 `inside` per program), and also without the ICG cells'
own power (`landing_without_icg_counts`). Per program, it is 0.865–0.974 of the flop arm and 1.437–1.568 of the tree arm. These levels belong to the routed gated build. Its layout, placement and clock tree differ from the ungated build,
and the registration does not separate those effects from gating (A4). The real power map's shape on a normalised
4×4 grid correlates with the ungated map at r 0.840–0.851 (`map_r_ungated`), across the two layouts.

**Other contrasts** (peak error in K; power error is `pow_rel`):

| Contrast | Stack | `ridge_map` peak | `field_model` peak | `ridge_map` power |
|---|---|---:|---:|---:|
| `real - flop` | g71 | −0.0018 | −0.0019 | −0.0005 |
| `real - flop` | S2 | −0.0006 | −0.0005 | +0.0002 |
| `real - tree` | g71 | +0.0021 | +0.0019 [+0.0010, +0.0027] | −0.0006 |
| `real - tree` | S2 | −0.0057 | +0.0125 [+0.0018, +0.0233] | +0.0000 |
| `real_budget - ungated` | g71 | −0.0345 [−0.0798, −0.0085] | −0.0474 [−0.0654, −0.0261] | +0.0140 [+0.0016, +0.0324] |
| `real_budget - ungated` | S2 | −0.1671 [−0.3094, −0.0248] | −0.1726 [−0.3121, −0.0332] | +0.0016 [+0.0008, +0.0030] |

- On errors, real gating is closest to the flop arm: no `real - flop` peak difference for `ridge_map` or
  `field_model` exceeds 0.002 K (`bayes_ref` +0.0054 on g71).
- `real_budget` scales the CPU down to 0.595 of its budget. That lowers peak errors in K, and raises relative power
  error slightly (g71 `ridge_map` +0.014). This is the same pattern part (a)'s budget arms showed.
- `field_model`'s `pow_rel` is not finite in any contrast (the estimator does not output power; the same in G110 and
  part (a)).
- `average` and `bayes_ref` are in `contrasts`. `real - ungated` `average` power error rises (g71 +0.0171
  [+0.0050, +0.0293]).

## 4. Dry prediction vs the sealed run

| Prediction (train CV, registration §4) | Sealed test | Matched |
|---|---|---|
| `real - ungated` −0.045 K (ridge, g71) | −0.0018 | verdict yes; size no (near 0) |
| −0.040 K (field, g71) | −0.0027 | verdict yes; size no |
| −0.024 K (ridge, S2) | −0.0041 | verdict yes; size no |
| −0.005 K (field, S2) | −0.0002 | verdict yes; size no (near 0) |
| Expected on test "about 0 to −0.05 K", from part (a)'s experience | −0.0041 to −0.0002 | yes |

As in part (a), the train-CV dry run overstated the size of the change, and the test differences sit near zero.

## 5. Caveats

- **4 test programs.** CIs are wide on S2 (`ridge_map` [−0.044, +0.029]). The bar is one-sided on the point
  difference, as registered.
- **One gated build** (Yosys ICG inference, ASAP7 ICGx1, routed at TT 1,400 ps), one process corner and one
  clock. Other gating styles, such as hand-placed or multi-level ICGs, are not tested.
- **Fixed budget.** The verdict concerns redistribution only (§2 scope). Absolute power savings are reported
  through `real_budget`.
- **Power error is relative** (an L2-norm ratio). It rises slightly in `real_budget`. A lower signal against the
  fixed 0.1 K sensor noise is a plausible cause, as in part (a), but this is not verified.

## 6. Files

| File | Role |
|---|---|
| `draft.md`, `registration.md` | design and the registered bar (owner option A, 28 Nov) |
| `flow.sh`, `capture.sh`, `capture_each.sh`, `check_power.py` | gated synthesis and route, window capture, power checks |
| `compare_levels.py`, `estimators.py`, `dry/` | train/cal levels and the dry estimator run |
| `check_test_inputs.py` | the metadata-only pre-registration input check |
| `run.py`, `../../../tests/test_f50b_run.py` | the sealed scorer and its test (test at the repo root) |
| `record/gated/` | the result and manifest of the single run |
