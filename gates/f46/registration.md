# F46 (G89) Registration: group-level conformal margins on unseen workloads, designs and hotspots

Registered 28 Nov 2026 after dry runs v1 and v2 (`dry/probe-v2.json`) and the owner's decisions (`draft.md` section 8,
items 1-10). The bar details were settled on the owner's go-ahead by two independent checks (items 11-18,
`dry/bar-details.md`). This file is committed before the sealed run.

## 1. Sealing and single pass

- The F46 test tags are new. The 5 Embench programs (`cubic`, `minver`, `nbody`, `primecount`, `st`) were captured
  by `capture/run.sh` (run v1) and never scored. The IHP and CVA6 k3-k4 maps come from G75's power reports and were
  never used as case sets. The hotspot generator was fixed in the draft (item 10) before any case was built.
- `build_cases.py` builds the five tags. It first proves that its recipe reproduces G109's g71 and s2 case sets
  exactly: every CaseSet key except the tag, plus PACT plumbing parity ≤ 0.01 K. Test temperatures are written only
  into the `.npz` files, never printed or summarised in metadata. `run.py` is the only code that reads them.
- **Normalisers:**
  - IHP: the mean of the active kernels k0–k3 (k4 is the sleep kernel; G53's and G75's definition).
  - CVA6 k3–k4: the mean of the tiled k0–k2 sums, which is G109's cva6 scale.
- **Workload seed:** one seed (89) on both stacks, as G84 and G109 use one seed across stacks.
- The scorer's plumbing was smoke-tested only on G109's own test split, which G109 already unsealed
  (`dry/smoke-v3.json`). No F46 tag was read.
- Order:
  1. the case build;
  2. the case hashes copied into `run.py` `CASE_SHA` and this file;
  3. this file committed;
  4. one run.

  `run.py` writes the fixed `record/gated` and refuses to start if it is not empty. Any refusal or crash after start
  is a FAIL record with `failed_control`, never a re-run.

## 2. Inputs (full hashes in `run.py` `PINNED` and `CASE_SHA`; the run exits if any differs)

| input | role |
|---|---|
| `gates/g109/runs/gated/{g71,s2}.npz` | train+cal (16 groups, 320 cases) for fitting and calibration; G109's test split as a continuity check |
| `gates/f46/cases/v1/{g71_workload,s2_workload,g71_ihp,g71_cva6,g71_hotspot}.npz` | the sealed test tags (CaseSet sha256 in `CASE_SHA`, from `build.json`) |
| `gates/f46/dry/probe.py` | arms (`_fit_arms`), folds, guard sweep |
| `gates/f46/dry/probe-v2.json` | dry floors: dwr_pool seed SD (g71 0.0065, s2 0.0373), held-out E - R seed SD |
| `opentsense/estimate/calibrate.py`, `opentsense/bench/learned.py`, `opentsense/bench/cases.py` | conformal_q, ridge_map, CaseSet |

Case hashes (filled from `build.json` before queueing): see `run.py` `CASE_SHA`.

## 3. Method

- **Estimator and score:** `ridge_map` (F43's best learned estimator) is fitted once on all train+cal. The
  conformity score is the max-over-map absolute error on the buried die (`bot` on g71, `base` on s2).
- **Calibration:** for seeds 0, 1 and 2, the scores come from 4-fold grouped out-of-fold errors over the 16
  train+cal groups.
- **Arms** (alpha = 0.10):
  - `pooled`;
  - `dwr_pool` (primary);
  - `dwr_gmax`;
  - `act_class`;
  - `ctrl_median` (alpha 0.50, the negative control).
- **Statistic:** coverage is the equal-weight mean over groups of each group's covered fraction, averaged over the 3
  seeds.
- **Guard (secondary c):**
  - T_lim is the 70th percentile of train+cal buried peaks.
  - Margins are chosen per seed on the train+cal out-of-fold predictions, at a realised violation of 1% and 5%.
  - They are applied to the test predictions.
  - E − R is the mean of seed-averaged per-case unthrottled shares.
  - Its 95% interval comes from 10,000 whole-group bootstrap draws (rng 89, linear percentiles).
  - The oracle sweep on the test cases is reported only.

## 4. Bar and verdict

| tag | K groups | bar = max(0.75, 0.90 - sqrt(0.09/K) - 3 x dry SD) | role |
|---|---|---|---|
| g71_workload | 5 | 0.75 | primary |
| s2_workload | 5 | 0.75 | primary |
| g71_ihp | 5 | 0.75 | secondary (b) |
| g71_hotspot | 8 | 0.774 | secondary (b) |
| g71_cva6 | 2 | 0.75 | report only |

- **PASS** iff dwr_pool coverage ≥ bar on both workload tags, ctrl_median coverage < bar on both workload tags, and
  every pre-test control holds.
- **INCONCLUSIVE** if ctrl_median reaches the bar on either workload tag.
- **FAIL** otherwise, including any refusal.
- **Secondary, outside the verdict:**
  - (a) dwr_gmax and act_class ≥ bar on the workload tags;
  - (b) dwr_pool ≥ bar on ihp and hotspot. This is INCONCLUSIVE on a tag where ctrl_median also reaches the bar. A
    FAIL is a valid RQ3 finding.
  - (c) on each workload tag, at 1% and 5%, all four of:
    - the E − R interval's lower bound > 0;
    - E − R ≥ 3 × the dry held-out SD;
    - E's violation ≤ target + 1.5 pp (1%) or + 2.0 pp (5%);
    - E's violation ≤ R's + 0.5 pp.
- Stated in advance: g71 at 5% almost surely fails "≥ 3 × dry SD" (3 × 0.0178 = 0.053 against a dry 0.005).
- δ keeps the owner's single-seed 3 × SD while the statistic is a 3-seed mean. This is the looser choice (unfloored
  g71 bar 0.746 instead of 0.755), disclosed.
- Never verdict inputs: g71_ring, G109's test split, the oracle guard.

**Pre-test controls**, all checked before any score:
- the pinned inputs;
- per tag: split all test; the registered group and case counts; no group shared with train+cal; G109's sensors,
  R, dies and map shape; CaseSet hash equal to `build.json`'s.

**During scoring:** finite out-of-fold scores, finite test predictions and readings, and a finite half-width for
every arm. Otherwise the run exits with a FAIL record.

## 5. Commands (from `opentsense/`, each once)

```
python gates/f46/build_cases.py gates/f46/cases/v1          # done before this file; build.json holds the hashes
python gates/f46/run.py gates/f46/cases/v1 gates/f46/runs/gated   # record: gates/f46/record/gated
```

## 6. Pre-registration checks (28 Nov 2026; nothing scored)

| check | result | file |
|---|---|---|
| Case build: G109 g71 and s2 reproduced key for key, PACT plumbing ≤ 0.005 K on every die, dynamic-power reader equal to G109's dyn_W | all pass; 266 s, 1.70 GB | `cases/v1/build.json` (sha256 49a4ec6f…) |
| Every pre-test control of `run.py` on the five built tags (counts 5/100, 5/100, 5/100, 2/40, 8/160) | all pass | `dry/test-inputs.json` |
| The dry floors reproduce under the pinned `probe.py` (f7e3c2a5; `probe-v2.json` was written by 95a53c0f, edited 4 min later) | summaries identical on all three dry tags | `dry/probe-v2-check.json` |
| Scorer plumbing on G109's unsealed test split, before and after the code clean-up | identical; dwr_pool 0.988 / 1.0, ctrl_median 0.475 / 0.429 | `dry/smoke-v3.json` |

Registered code (sha256): `run.py` 4b2534bcb9d173d991af25318cdacace7bb99147380ccbbcd44cffb993038e73,
`build_cases.py` c88a4310182d716be0beef4658a338149908f79fd1105841d1ea35fca49d7673. The sealed run uses these files
unchanged.

_Wording edited on 10 Dec 2026 to drop internal process notes; bars, rules, seeds and pins unchanged._
