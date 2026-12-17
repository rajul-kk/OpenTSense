# F46 (G89): Group-Level Conformal Margins on Unseen Workloads, Designs and Hotspots (RQ3) — **PASS**

- **Date:** 28 Nov 2026
- **Verdict:** **PASS**. `failed_control: null`. Every pinned input and all 5 CaseSet hashes were verified before
  scoring. Both primary bars and both negative controls hold.
- **Registration:** [registration.md](registration.md) (queued `#472`, the last of `#463`–`#472`, before the
  single sealed run). `run.py` sha256 `4b2534bc…`, as registered.
- **Record:** [record/gated/result.json](record/gated/result.json) (sha256 `9c9921b6…`),
  [record/gated/manifest.json](record/gated/manifest.json), [record/gated/run.log](record/gated/run.log).
- **Run:** `python gates/f46/run.py gates/f46/cases/v1 gates/f46/runs/gated` under a light slot (1 GB); `rc=0`,
  102.9 s, 0.232 GB peak (`wall_s`, `peak_rss_GB`).

All numbers below come from `record/gated/result.json`. Coverage is the equal-weight mean over test groups of each
group's covered fraction, averaged over calibration seeds 0, 1 and 2 (`scores.<tag>.arms.<arm>.group_mean`). The
estimator is `ridge_map`. The score is the max-over-map error on the buried die (`bot` on g71, `base` on s2), and
alpha is 0.10 (the control `ctrl_median` uses 0.50).

## 1. Verdict bars

| Bar | Rule (registration §4) | Result | Holds |
| --- | --- | --- | --- |
| Primary, `g71_workload` | `dwr_pool` coverage ≥ 0.75 | 0.993 | yes |
| Primary, `s2_workload` | `dwr_pool` coverage ≥ 0.75 | 1.000 | yes |
| Control, `g71_workload` | `ctrl_median` coverage < 0.75 | 0.320 | yes |
| Control, `s2_workload` | `ctrl_median` coverage < 0.75 | 0.260 | yes |

The 5 unseen Embench programs (`cubic`, `minver`, `nbody`, `primecount`, `st`) were never seen in training. On them,
the group-level (Dunn–Wasserman–Ramdas, pooled) margin covers 99.3% of g71 cases and every s2 case. On g71 its
half-width is 1.354 K, and the worst group is `nbody` at 0.967. The alpha-0.50 control lands far below the bar, so
the test does not pass trivially.

## 2. All arms, all tags

Coverage, with the worst group in brackets. The half-width in K is the seed-mean `half_width_K`.

| Tag (K groups, bar) | `pooled` | `dwr_pool` | `dwr_gmax` | `act_class` | `ctrl_median` |
| --- | --- | --- | --- | --- | --- |
| `g71_workload` (5, 0.75) | 0.903 [0.867] | **0.993** [0.967] | 1.000 [1.000] | 0.973 [0.933] | 0.320 [0.050] |
| `s2_workload` (5, 0.75) | 0.993 [0.967] | **1.000** [1.000] | 1.000 [1.000] | 1.000 [1.000] | 0.260 [0.000] |
| `g71_ihp` (5, 0.75) | 0.000 | **0.000** | 1.000 [1.000] | 0.800 [0.550] | 0.000 |
| `g71_hotspot` (8, 0.774) | 0.000 | **0.000** | 0.000 | 0.000 | 0.000 |
| `g71_cva6` (2, report only) | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| half-width, g71 (K) | 1.02 | 1.35 | 4.57 | 1.73 (workload) / 3.41 (ihp) | 0.53 |
| half-width, s2 (K) | 0.86 | 1.03 | 2.00 | 1.17 | 0.41 |

`act_class` maps each test case into one of 3 activity bins fitted once on train+cal, so its mean half-width varies with
the tag's bin mix: 3.11 K on hotspot and 3.56 K on cva6.

## 3. Secondary checks (outside the verdict)

| Check | Rule | Result | Holds |
| --- | --- | --- | --- |
| (a) `dwr_gmax`, `act_class` on both workload tags | ≥ 0.75 | 1.000 / 0.973 (g71), 1.000 / 1.000 (s2) | yes, all 4 |
| (b) `dwr_pool` on `g71_ihp` | ≥ 0.75; INCONCLUSIVE if `ctrl_median` also reaches it | 0.000 (`ctrl_median` 0.000) | **no: FAIL** |
| (b) `dwr_pool` on `g71_hotspot` | ≥ 0.774; same rule | 0.000 (`ctrl_median` 0.000) | **no: FAIL** |
| (c) guard, `g71_workload` at 1% | four conjuncts | E − R +0.03, CI [0.00, 0.07]; viol E 0.00, R 0.00 | **no** (CI lower bound not > 0) |
| (c) guard, `g71_workload` at 5% | four conjuncts | E − R +0.02, CI [0.00, 0.04]; viol E 0.03, R 0.01 | **no** (CI; < 3 × 0.0178; E > R + 0.5 pp) |
| (c) guard, `s2_workload` at 1% | four conjuncts | E − R +0.32, CI [0.03, 0.67]; viol E 0.04, R 0.03 | **no** (E > 1% + 1.5 pp; E > R + 0.5 pp) |
| (c) guard, `s2_workload` at 5% | four conjuncts | E − R +0.34, CI [0.05, 0.69]; viol E 0.09, R 0.04 | **no** (E > 5% + 2.0 pp; E > R + 0.5 pp) |

Per-conjunct results are in `secondary.c`. E is the estimate-driven guard and R is the raw-sensor guard. E − R is the
throughput gain.

**What (b) shows.** The margins calibrated on G109's 16 train+cal programs (15 Embench and `idle`) hold on unseen
*programs* on the same design. They do not hold on an unseen *design* (IHP maps), or on *spatially concentrated
hotspots* (the block's usual total power, 75% of it on a small moving rectangle). On IHP, every pooled-score arm covers no case, while the per-group maximum (`dwr_gmax`, 4.57 K wide)
covers all of them and `act_class` covers 0.80. On hotspots, no arm covers any case. 75% of hotspot cases exceed the
train+cal T_lim of 51.256 K, against 35% on g71_workload (`guard.v1.exceed_frac`). The hotspot errors lie beyond even
the widest margin. Both failures are real: `ctrl_median` is 0.000 on both tags, so neither is INCONCLUSIVE. This is
the RQ3 finding the registration allowed for. Group-level conformal holds coverage on unseen programs, where the naive
`pooled` margin already covers 0.903 (g71) and 0.993 (s2). It does not fix G69's moving-hotspot failure: concentrated
hotspots score 0.000 here too. It does not cover a new design either.

**What (c) shows.** The guard comparison from G81c, carried into F46, fails at matched violation on both stacks.
- On s2, E keeps a large throughput gain (+0.32 to +0.34), but its realised test violation exceeds both the target
  and R's (0.04 against R's 0.03 at 1%; 0.09 against 0.04 at 5%). The margin chosen on train+cal out-of-fold errors
  is too tight for the new programs.
- On g71, E and R almost tie (+0.02 to +0.03), and the interval touches 0.
- Stated in advance (registration §4): g71 at 5% would fail "≥ 3 × dry SD". It did (0.02 < 0.053).

## 4. Dry predictions vs the sealed run

| Prediction (dry v2 on the train tags, `dry/probe-v2.json`) | Sealed test | Matched |
| --- | --- | --- |
| `dwr_pool` ≥ 0.75 on both stacks (dry 0.948 g71, 0.939 s2) | 0.993, 1.000 | yes (higher on test) |
| `ctrl_median` well under 0.75 (dry 0.522, 0.564) | 0.320, 0.260 | yes |
| `pooled` under-covers s2 (dry 0.842, worst group 0.000) | 0.993 | **no** (cause not attributed; `ctrl_median` also fell, 0.564 → 0.260) |
| Guard g71 E − R small (dry +0.005 at 5%) | +0.02 at 5% (+0.03 at 1%) | sign yes, size no (4× dry); fails (c) as stated |
| Guard s2 E − R large (dry +0.170 at 5%, viol E 0.055) | +0.34, viol E 0.09 (R 0.04) | direction yes (2× dry); violation worse and fails (c) |

No dry run scored IHP or hotspot cases (they were sealed), so (b) had no dry prediction.

## 5. Continuity check (never a verdict input)

The same fit and calibration, scored on G109's already-unsealed test split, reproduces the pre-run smoke
(`dry/smoke-v3.json`). `dwr_pool` is 0.988 (g71) and 1.000 (s2), and `ctrl_median` is 0.475 and 0.429
(`g109_test_continuity`).

## 6. Caveats

- **Few groups.** K = 5 per workload tag, so one group moves coverage by up to 0.2. The bar's `sqrt(0.09/K)` term
  allows for this. The primary results sit 0.243 (g71) and 0.250 (s2) above the bar.
- **Loose δ.** δ uses the single-seed SD while the statistic is a 3-seed mean (registration §4). This loosens the
  unfloored g71 bar from 0.755 to 0.746. Both bars are floored at 0.75, and the primary results clear 0.755 too.
- **Cost of coverage.** `dwr_pool` is wider than `pooled` (g71 1.35 against 1.02 K). Coverage near 1.0 on the
  workload tags suggests the margin is conservative for unseen programs on this design.
- **cva6 is report-only** (K = 2). Every arm scores 0.000 there, which agrees with (b).
- **One seed (89)** for the workload powers on both stacks, following G84 and G109.

## 7. Files

| File | Role |
| --- | --- |
| `draft.md` | design, owner decisions (§8 items 1–10) and delegated bar details (items 11–18) |
| `registration.md` | the registered method, bars and controls |
| `build_cases.py`, `cases/v1/build.json` | the case build and its proof that it reproduces G109 (the `.npz` files are gitignored) |
| `run.py`, `tests/test_f46_run.py` | the sealed scorer and its tests |
| `check_test_inputs.py`, `dry/` | pre-registration checks, dry floors and smoke runs |
| `record/gated/` | the result, manifest and log of the single run |

## Replay on later code (17 Dec 2026)

`opentsense/bench/cases.py` changed after the run (15fa2eb, 14 Dec: refusals for misshapen or non-finite predictions and duplicate die names; no arithmetic changed). Rerun of `run.py` on that code into a scratch folder with a scratch record: `result.json` is identical to `record/gated/result.json`; the manifest differs only in the `cases.py` pin, the commit and the time. The registration keeps the pins at the run; the new hashes are recorded here:

| File | sha256 at the run | sha256 now |
|---|---|---|
| `opentsense/bench/cases.py` | `ba4322c2c4859b2a1aad36aae7ae1e6af8b85da862f02316ad32b4d201b0ebbe` | `b973b17aa9aa51b5ae3664c1fbfd1f3ec0729bb0430cae64024aa9d744f9b8ae` |
