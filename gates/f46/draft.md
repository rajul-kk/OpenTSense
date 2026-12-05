# F46 (G89): Unseen Workloads, Unseen Designs, and Group-Level Conformal Margins (DRAFT, 25 Nov 2026)

Plan rank 4 (the gates plan, row 58), `todo-gates.md` row F46, RQ3 (unseen workloads, unseen designs, and
calibrated uncertainty). Builds on exploratory `G57a/b` (split conformal held under a mild shift), `G66`/`G69` (margins
failed under moving-hotspot family F3: estimate +13.8 pp, raw +2.4 pp over oracle), and `G81c` (`failures.md:26`:
estimate policy `E` failed the throughput clause by 0.03 pp only because `R` violated more, 0.73% vs 0.39%, while `E`
sat at the 0 K margin floor).

## 1. Question and framing

1. **Uncertainty under group shift:** Do group-level conformal margins (Dunn–Wasserman–Ramdas, JASA 2023) and
   activity-class conformal margins, using a **max-over-map** score on the buried die, hold target coverage ($1 - \alpha
   = 0.90$) on **unseen workload groups** and **unseen designs**, where naive pooled split conformal under-covers hard
   unseen groups?
2. **Guard policies at matched violation (G81c lesson):** When throttling margins are compared at **matched realised
   violation rate** (allowing negative margins, removing G81c's 0 K floor), does the estimate-driven policy `E`
   (`ridge_map` predicted peak) deliver higher unthrottled throughput than the raw-sensor policy `R` (buried sensor max)?
3. **No pooled claims (`L23`, `A4`):** Coverage, worst-group coverage, interval half-width (K), and matched-violation
   throughput are reported **per hold-out tag**, never pooled across seen and unseen tags.

## 2. Existing case sets and the sealing problem

### Already-unsealed sets (disclosed)

G110 (`gates/g110/README.md`), F44 (`gates/f44/`), and F45 (`gates/f45/`) already scored the `test` splits of the
frozen G109 benchmark sets:

| Set on disk | Role in G109 | Split (`train/cal/test`) | SHA-256 prefix | Sealing status for F46 |
|---|---|---:|---|---|
| `gates/g109/runs/gated/g71.npz` | seen stack (2-die, buried `bot`) | 240 / 80 / 80 (12 / 4 / 4 groups) | `ad8dcd19…` | `test` unsealed (G110, F44, F45); `train+cal` (16 groups) used for F46 dry & calibration |
| `gates/g109/runs/gated/s2.npz` | seen stack (9-die HBM, buried `base`) | 240 / 80 / 80 (12 / 4 / 4 groups) | `f5e8caf0…` | `test` unsealed (G110); `train+cal` (16 groups) used for F46 dry & calibration |
| `gates/g109/runs/amend/g71_p_asap7_ring.npz` | `g71` + G106 ring sensors ($\sigma = 0.554$ K) | 240 / 80 / 80 | `bf5988e6…` | `test` unsealed (G110); `train+cal` used for F46 dry |
| `gates/g109/runs/amend/cva6.npz` | `unseen-design` (`cva6` `k0–k2`, **FF**) | 0 / 0 / 60 (3 groups) | `68fe6151…` | `test` unsealed in G110 (`ridge_map` bot peak 0.285 K, top 3.718 K) |
| `gates/g109/runs/gated/s4.npz` | `unseen-stack` (3-tier) | 0 / 0 / 400 (20 groups) | `78c630bb…` | `test` unsealed in G110; fixed-dimension learners (`ridge_map`) cannot run |

**Sealing problem (stated plainly):** Scoring F46 only on G109's existing `test` splits (`g71`, `s2`, `cva6`) would
re-read already-unsealed test splits (and only gives 4 test groups on `g71`/`s2` and 3 on `cva6`).

### Unused, genuinely sealed source inputs already on disk (zero Docker to build)

Three real-activity / real-design source records sit on disk and have **never** been scored by any thermal estimator:

1. **G81d2 correlated SoC offload (`gates/g81d2/runs/main/timelines.npz`):** 3 sustained Rocket + Gemmini offload
   workloads (`mm`, `conv`, `mlp1`: Gemmini busy 0.972–0.999, Rocket retire 0.006–0.049, anti-correlated $r = -0.58$ to
   $-0.88$; `gates/g81d2/record/result.json`). Never converted to thermal fields or scored.
2. **Unused `cva6` FF kernels (`gates/g75/runs/main/power/cva6_{k3,k4}.txt` + `_build/g52/asap7-cva6/inst_loc.csv`):**
   two additional `cva6` kernels (0.0844 W, 0.0751 W; `gates/g75/record/result.json`) omitted from G109's `cva6.npz`
   (which used only `k0–k2`). Corner FF, stated separately from TT.
3. **IHP SG13G2 Ibex (`gates/g75/runs/main/power/ihp_{k0..k4}.txt` + `_build/g53/ihp-sg13g2-ibex/inst_loc.csv`):** 5
   real-activity kernels on a different PDK (IHP SG13G2, typ 1.2 V 25 °C) and routed floorplan, never used in G109 or
   G110.
4. **Moving-hotspot spatial families (G69 `F3` analogue):** clustered/shifted active sub-blocks across the `g71_3d` die
   (e.g. 8 disjoint spatial-cluster groups × 20 cases = 160 cases), directly testing the moving-hotspot regime that
   broke G69 by +13.8 pp.

### Proposed new sealed F46 test suite and build cost

Reuse the frozen, SHA-pinned `g71_3d` PACT sparse operator (`gates/g71/runs/main/3d/operator/pact.A.npz`, sha
`4c2f7a22…`, plumbing parity 0.005 K) via the exact builder path in `gates/g109/amend_cases.py` (**zero Docker
captures**; fresh noise seed `89`):
- `unseen-offload`: `g81d2` `mm`, `conv`, `mlp1` correlated CPU↔TPU duty timelines on `g71_3d` (60 cases, 3 groups — or
  segmented into phase groups).
- `unseen-hotspot`: moving-hotspot clustered sub-block families on `g71_3d` (160 cases, 8 groups).
- `unseen-design-ihp`: `ihp_k0..k4` (typ 1.2 V) on `g71_3d` (100 cases, 5 groups).
- `unseen-design-cva6`: `cva6_k3..k4` (FF) on `g71_3d` (40 cases, 2 groups; reported separately from IHP because of corner
  FF, and optionally alongside disclosed unsealed `cva6_k0..k2`).
- **Build cost:** ~360 steady linear solves through the factored `g71_3d` sparse LU takes **~45–60 s wall time and
  ~1.5 GB peak RAM** on the host (benchmark: `gates/g109/amend_cases.py` built 460 cases in `70.1 s`, `1.484 GB` RSS).

## 3. Calibration group-count constraint, arms, and control

### Finite-group requirement for exact group-level conformal

For $K$ exchangeable calibration groups and miscoverage $\alpha$, the finite-group conformal level
$(K + 1)(1 - \alpha) / K$ is finite iff $K \ge (1 - \alpha) / \alpha$:
- At $\alpha = 0.10$ (`protocol.md` default), exact group-level conformal requires **$K \ge 9$ calibration groups**.
- G109's `cal` split alone has $K = 4$ groups (`depthconv`, `slre`, `wikisort`, `xgboost`), for which exact group-level
  conformal returns $+\infty$ at $\alpha = 0.10$.
- **Solution:** compute out-of-group calibration residuals via grouped cross-validation over all $K = 16$ `train + cal`
  groups on `g71` (and `s2`), keeping the estimator fitted on `train + cal` and calibration residuals strictly
  out-of-group (in the dry probe: nested 4-fold grouped OOF, $K = 12$ dev groups per outer fold).

### Score, arms, and control

- **Estimator & die:** `ridge_map` (F43's best learned estimator), buried die (`bot` on `g71`, `base` on `s2`).
- **Conformity score:** max-over-map error $s_i = \max_{(y,x)} |T_{\text{true}}(i, d, y, x) - \hat{T}(i, d, y, x)|$ (K),
  defining a simultaneous map band $[\hat{T} - q, \hat{T} + q]$ that covers the entire buried die iff $s_i \le q$.
- **Arms:**
  1. `pooled` (baseline): naive split conformal `conformal_q(s_cal, alpha)` treating all calibration cases as i.i.d.
  2. `dwr_pool` (candidate): Dunn–Wasserman–Ramdas group-averaged CDF quantile (each calibration group has weight $1/K$;
     continuous finite-group threshold $(K+1)(1-\alpha) / K$, which equals `conformal_q` on singleton groups and stays
     strictly tighter than `dwr_gmax` on multi-case groups).
  3. `dwr_gmax` (candidate, simultaneous group bound): `conformal_q` over the $K$ per-group maxima $\max_{i \in g} s_i$
     (exact finite-sample guarantee that all cases in a new exchangeable group are covered with probability $\ge 1 - \alpha$).
  4. `act_class` (candidate): activity-class conformal binned into 3 terciles on an observable reading-only feature — the
     cross-die sensor temperature gradient $\bar{y}_{\text{bur}} - \bar{y}_{\text{top}}$ (zero truth leakage; correlates
     with $s_i$ at $r = -0.636$ on `g71` and $r = -0.751$ on `s2` on `train+cal`, capturing low-power/idle transitions
     without ambient dependence) — with bin edges and per-class quantiles fitted strictly on calibration data.
  5. `ctrl_median` (absolute negative control, `L92`): `conformal_q(s_cal, 0.50)`. Defined absolutely (50% nominal
     coverage vs 90% target); **must fail** the coverage bar on every hold-out tag, otherwise the gate is `INCONCLUSIVE`.
- **Matched-violation guard policy comparison (G81c):**
  - Thermal limit $T_{\text{lim}}$ fixed on calibration folds only (70th percentile of calibration true peaks, matching
    `gates/g81c/g81c.py:96`).
  - Estimate policy `E` (`ridge_map` predicted buried peak) vs Raw sensor policy `R` (max buried sensor reading).
  - For each target realised violation $v^* \in \{1\%, 5\%\}$, sweep exact candidate margins (allowing negative margins,
    fixing G81c's 0 K floor) to find the maximum unthrottled fraction (`throughput`) achieving realised violation
    $\le v^*$, and compare paired `throughput_E - throughput_R`.

## 4. Dry probe (v1 — train/cal only; `dry/probe-v1.json`, `dry/probe-v1.log`)

- **A10 single-tag timing (`dry/probe-v1-timing.json`, `OMP_NUM_THREADS=4`):** `g71_ideal` (3 seeds × 4 outer folds × 5
  `ridge_map` fits = 60 fits) took **120.62 s** and **0.165 GB** peak RSS.
- **Full 3-tag dry run (`dry/probe-v1.json`, `dry/probe-v1.log`):** **651.67 s** total (`g71_ideal` 127.79 s, `s2_ideal`
  287.58 s, `g71_ring` 236.30 s), **0.165 GB** peak RSS, `rc=0`. Strictly `train + cal` (320 cases, 16 groups per tag);
  zero `test` cases read.

### Conformal coverage & half-width per tag (mean over 3 fold seeds; SD = dry noise floor; target $1 - \alpha = 0.90$)

| Tag (die) | Arm | Overall cov (SD) | Worst-group cov (worst group) | Groups $\ge 0.90$ | Mean half-width $q$ (SD) |
|---|---|---:|---:|---:|---:|
| `g71_ideal` (`bot`) | `pooled` | 0.898 (0.031) | 0.200 (`idle`) | 0.771 | 1.029 K (0.034) |
| | `dwr_pool` | **0.948** (0.007) | 0.217 (`idle`) | 0.917 | 3.085 K (0.166) |
| | `dwr_gmax` | **0.953** (0.003) | 0.267 (`idle`) | 0.938 | 3.899 K (0.192) |
| | `act_class` | **0.940** (0.005) | 0.250 (`idle`) | 0.896 | 2.236 K (0.211) |
| | `ctrl_median` | 0.522 (0.090) | 0.017 (`nettle-aes`/`edn`/`idle`) | 0.104 | 0.545 K (0.020) |
| `s2_ideal` (`base`) | `pooled` | **0.842** (0.014) | **0.000** (`depthconv`) | 0.750 | 0.925 K (0.009) |
| | `dwr_pool` | **0.939** (0.037) | 0.350 (`idle`/`depthconv`) | 0.875 | 1.848 K (0.219) |
| | `dwr_gmax` | **0.959** (0.009) | 0.517 (`idle`/`depthconv`) | 0.896 | 2.358 K (0.287) |
| | `act_class` | 0.862 (0.021) | 0.217 (`depthconv`) | 0.750 | 1.488 K (0.077) |
| | `ctrl_median` | 0.564 (0.054) | 0.000 (`depthconv`) | 0.396 | 0.446 K (0.008) |
| `g71_ring` (`bot`) | `pooled` | 0.905 (0.029) | 0.033 (`idle`) | 0.854 | 1.242 K (0.056) |
| | `dwr_pool` | **0.943** (0.005) | 0.100 (`idle`) | 0.938 | 3.660 K (0.184) |
| | `dwr_gmax` | **0.948** (0.005) | 0.167 (`idle`) | 0.938 | 4.773 K (0.275) |
| | `act_class` | **0.942** (0.007) | 0.117 (`idle`) | 0.938 | 2.680 K (0.164) |
| | `ctrl_median` | 0.509 (0.069) | 0.000 (`idle`) | 0.083 | 0.597 K (0.027) |

### Matched-violation guard policy comparison (`E` vs `R`, negative margins allowed; `dry/probe-v1.json`)

| Tag | Target viol | `E` throughput | `R` throughput | `E − R` (SD = floor) |
|---|---:|---:|---:|---:|
| `g71_ideal` | 1% | 0.7021 | 0.6937 | +0.0083 (0.0048) |
| `g71_ideal` | 5% | 0.7490 | 0.7469 | +0.0021 (0.0018) |
| `s2_ideal` | 1% | 0.6562 | 0.4802 | **+0.1760** (0.0243) |
| `s2_ideal` | 5% | 0.7323 | 0.5687 | **+0.1635** (0.0065) |
| `g71_ring` | 1% | 0.7000 | 0.6802 | +0.0198 (0.0095) |
| `g71_ring` | 5% | 0.7490 | 0.7344 | +0.0146 (0.0110) |

### What the dry probe shows

- **Naive `pooled` split conformal breaks on unseen groups:** on `s2_ideal`, overall coverage drops to **0.842**
  (−5.8 pp below 0.90) with **0.000** coverage on `depthconv` across all 3 seeds (and 3/16 groups below 0.90 on seed 0:
  `depthconv` 0.00, `wikisort` 0.25, `idle` 0.50). On `g71_ideal`, `pooled` averages **0.898** (0.863 on seed 0, with
  6/16 unseen groups below 0.90: `idle` 0.20, `edn` 0.65, `nettle-sha256` 0.70, `nettle-aes` 0.75, `aha-mont64` 0.85,
  `sglib-combined` 0.85).
- **DWR group-level conformal (`dwr_pool` and `dwr_gmax`) holds $\ge 0.90$ on every tag:** `dwr_pool` reaches
  **0.948 / 0.939 / 0.943** (15/16 groups $\ge 0.90$ on seed 0 across all 3 tags; only the sleep-dominated outlier
  `idle` misses when held out of training), at 21–23% tighter half-width than `dwr_gmax` (`3.09` vs `3.90 K`, `1.85` vs
  `2.36 K`, `3.66` vs `4.77 K`).
- **Activity-class conformal (`act_class`) trades width for calibration-group count:** on `g71_ideal` and `g71_ring`,
  it holds coverage (**0.940 / 0.942**) at **27–28% tighter half-width** than `dwr_pool` (`2.24` vs `3.09 K`, `2.68` vs
  `3.66 K`). On `s2_ideal`, splitting 12 calibration groups into 3 tercile bins leaves too few groups per bin for exact
  DWR, falling back to pooled `conformal_q` inside bins and under-covering at **0.862**.
- **Control validity (`L92`):** `ctrl_median` lands at **0.509–0.564** (worst-group 0.000–0.017) and fails cleanly on
  every tag.
- **Matched-violation guard policy (G81c):** `E` beats `R` on every tag and violation level, with a large gain on
  `s2_ideal` (**+16.4 pp** at 5% violation, >25× its 0.0065 floor; **+17.6 pp** at 1%) and smaller positive gains on
  `g71_ring` (+1.5–2.0 pp) and `g71_ideal` (+0.2–0.8 pp, where 8 ideal buried sensors already track the peak closely
  once a fixed offset margin is allowed — consistent with G65 and G81c).

### Dry probe v2 (review fixes, 26 Nov 2026; `dry/probe-v2.json`, `dry/probe-v2.log`)

Review round 1 found three problems in v1. v2 reruns the same folds and seeds with fixes (403.09 s, 0.166 GB peak,
`rc=0`, train+cal only). The conformal coverage and half-width numbers are identical to v1 (same code path,
deterministic).

1. **Guard margins were tuned on the scored cases (v1, oracle).** v1's `E − R` swept each policy's margin over the
   same out-of-fold cases it then scored, so the operating point was an oracle one. v2 also chooses each margin on the
   dev fold's inner out-of-fold predictions and applies it to the held-out fold (deployable). The realised violation is
   then not matched exactly.

   | Tag | Target | Held-out `E − R` (SD) | Realised viol `E` / `R` | v1 oracle `E − R` |
   |---|---:|---:|---:|---:|
   | `g71_ideal` | 1% | +0.0073 (0.0048) | 0.0083 / 0.0115 | +0.0083 |
   | `g71_ideal` | 5% | +0.005 (0.0178) | 0.047 / 0.045 | +0.0021 |
   | `s2_ideal` | 1% | **+0.151** (0.0154) | 0.0156 / 0.026 | +0.1760 |
   | `s2_ideal` | 5% | **+0.170** (0.0213) | 0.055 / 0.064 | +0.1635 |
   | `g71_ring` | 1% | +0.0188 (0.0083) | 0.0073 / 0.0062 | +0.0198 |
   | `g71_ring` | 5% | +0.014 (0.0130) | 0.042 / 0.039 | +0.0146 |

   The `s2` gain survives held-out margins (9.8 and 8.0 seed SD at 1% and 5%). On `g71_ideal` and `g71_ring`, the held-out gain is
   0.3–2.3 seed SD from zero, so it is not separated. On `s2`, held-out violation overshoots the target for both policies (1.6% / 2.6% at 1%; 5.5% /
   6.4% at 5%), and `R` overshoots more. A bar on throughput must therefore also bound the realised violation, or
   compare at the realised violation.
2. **Calibration residuals vs held-out residuals.** Inner models see 9 of the 12 dev groups. The per-fold ratio of the
   median inner (calibration) residual to the median held-out residual has a median of 1.035 / 1.016 / 1.026 (`g71_ideal` /
   `s2_ideal` / `g71_ring`), with a range of 0.55–1.94 across folds. So there is no systematic inflation at the median;
   the upper tail, which the 90% quantile uses, was not measured. Most of the 0.94–0.96 DWR coverage is expected from
   the finite-group level itself: with K = 12 dev groups the DWR level is 13 × 0.9 / 12 = 0.975, and `dwr_gmax` takes
   the largest of the 12 group maxima. The fold-to-fold spread is large.
3. **`act_class` bin fallbacks.** On `s2_ideal`, 13 of 36 bin fits (3 seeds × 4 folds × 3 bins) had too few groups for
   a finite DWR quantile and fell back to pooled `conformal_q` inside the bin. On `g71_ideal` and `g71_ring`, all 36
   used DWR. This explains `act_class`'s under-coverage on `s2` (0.861).

Also corrected: `act_class` on `s2_ideal` is 0.861 to 3 dp (`0.8615`; the v1 text above rounds it to 0.862).

### Design points raised in review (for the owner questions)

- **Unseen design is a power-pattern shift only.** `unseen-design-ihp` and `unseen-design-cva6` place another
  floorplan's power onto the frozen `g71_3d` stack and operator. They test a new power pattern, not a new geometry or
  stack, and must be named that way.
- **`unseen-hotspot` is synthetic.** Its generator (cluster sizes, positions, power levels, seed) must be written into
  the registration before any case is built or scored.
- **`unseen-offload` has no mapping yet.** G81d2 gives Rocket and Gemmini duty timelines, not tile power. The mapping
  of these onto `g71_3d` tiles (which blocks, what power per unit duty) needs to be stated, or the tag dropped.

## 5. Proposed primary contrasts and bars (for owner decision — not fixed)

1. **Control validity (`L92`):** `ctrl_median` must fail target coverage ($< 1 - \alpha$ minus margin) on every hold-out
   tag; any tag where `ctrl_median` passes renders the verdict `INCONCLUSIVE`.
2. **Conformal coverage per hold-out tag (never pooled):**
   - Primary candidate (`dwr_pool` or `act_class`; owner Q3) holds target coverage $\ge 1 - \alpha - \delta_{\text{cov}}$
     (with $\delta_{\text{cov}}$ set from finite-group sampling spread + $3\times$ dry coverage floor) per exchangeable
     unseen-workload tag, and improves worst-group coverage over `pooled` where `pooled` under-covers.
   - On non-exchangeable shift tags (`unseen-offload`, `unseen-hotspot`, `unseen-design-*`), report both coverage and
     half-width honestly per tag (whether group conformal holds or breaks under design/hotspot shift is itself a core RQ3
     finding).
3. **Matched-violation guard policy (G81c):** at matched realised violation $v^* \in \{1\%, 5\%\}$, `E` beats `R` on
   unthrottled throughput by $\ge 3\times$ the dry throughput floor with group-bootstrap 95% CI $> 0$.

## 6. Lints checked

- **A2:** every consumed case set SHA-pinned in `probe-v1.json`; new sealed sets will verify tile totals against G75
  records (`<= 1e-3`) and PACT plumbing (`<= 0.01 K`) as in `amend_cases.py`.
- **A4 / L23:** every hold-out tag reported separately (never pooled); identical case masks and thermal limits for `E`
  and `R` in the matched-violation comparison; explicit non-`assert` check that `"test"` never enters dry indices.
- **A6 / A7 / A8:** reuses `opentsense/estimate/calibrate.py` (`conformal_q`), `opentsense/bench/cases.py` (`CaseSet`),
  `opentsense/bench/learned.py` (`REGISTRY`, `group_folds`); all probe functions pure with CLI inside `main()`.
- **A10:** 1 hold-out tag (`g71_ideal`) timed first (`dry/probe-v1-timing.json`) before running all 3 dry tags.
- **A14:** versioned outputs (`dry/probe-v1.json`, `dry/probe-v1.log`).
- **A25:** every dry number cites `dry/probe-v1.json`; all dataset facts cite G109/G110/G75/G81d2 records.
- **L43 / L57 / L76 / L87 / L92 / L96:** nested grouped OOF prevents in-sample residual optimism; 3-seed SD gives dry
  floors; `ctrl_median` is an absolute fail-guaranteed control; point-estimator residual spread is inspected per group
  before reading margins.

## 7. Owner questions (recommendation first; bars stay the owner's)

1. **New sealed test suite vs unsealed G109 splits:**
   - *(a) Recommended:* build the 4 new sealed tags on the frozen `g71_3d` PACT operator (`unseen-offload` from `g81d2`,
     `unseen-hotspot` moving-hotspot clusters, `unseen-design-ihp` from `ihp_k0..k4`, `unseen-design-cva6` from unused
     `cva6_k3..k4`; ~1 min host CPU, zero Docker) and report G109's existing `g71`/`s2`/`cva6_k0..k2` separately as
     disclosed unsealed continuity checks.
   - *(b)* Score G109's existing `test` splits + `cva6.npz` only (disclosed unsealed; zero build cost, 4 / 3 groups).
2. **Calibration pool and target $\alpha$:**
   - *(a) Recommended:* grouped OOF residuals over all $K = 16$ `train+cal` groups at $\alpha = 0.10$ (90% target),
     satisfying $K \ge (1-\alpha)/\alpha = 9$ for finite exact DWR quantiles.
   - *(b)* Calibrate on G109's 4 `cal` groups only at $\alpha = 0.20$ (80% target, $K = 4 \ge 4$).
3. **Primary conformal arm:**
   - *(a) Recommended:* gate `dwr_pool` (marginal group-level coverage) and `act_class` (regime-adaptive width) with
     `dwr_gmax` reported for simultaneous worst-group safety.
   - *(b)* Gate `dwr_gmax` as primary if strict per-group simultaneous safety is preferred over width.
4. **G81c matched-violation guard comparison:**
   - *(a) Recommended:* gate `E > R` throughput at matched realised violation $v^* = 5\%$ (and report $1\%$, allowing
     negative margins) per hold-out tag.
   - *(b)* Report the matched-violation curves without gating them.
5. **Pass bar on non-exchangeable shift tags (`unseen-design`, `unseen-hotspot`):**
   - *(a) Recommended:* gate target coverage on exchangeable unseen-workload tags and matched-violation `E > R` across
     tags, while **reporting** coverage degradation on `unseen-design` and `unseen-hotspot` (since distribution-free
     conformal guarantees assume exchangeability and do not theoretically guarantee shift coverage without adaptation).
   - *(b)* Require target coverage on `unseen-hotspot` / `unseen-design` as well (expects `FAIL` if design shift breaks
     exchangeability, which is itself a valid RQ3 outcome).

## 8. Owner decisions (26 Nov 2026, after dry v2)

1. **Test set:** build the new sealed suite on the frozen `g71_3d` stack. IHP and CVA6 `k3–k4` are named as
   power-pattern shifts, not new stacks. The moving-hotspot generator is fixed in the registration before any case is
   built. `unseen-offload` is included only if a tile mapping for the G81d2 duty timelines can be stated; otherwise
   it is dropped. G109's used `test` splits are reported separately as disclosed continuity checks.
2. **Calibration:** out-of-fold residuals over all 16 `train+cal` groups, α = 0.10 (90% target).
3. **Primary arm:** `dwr_pool` only. `dwr_gmax` and `act_class` are reported, not gated (`act_class` changes method
   when a bin has too few groups).
4. **Guard comparison (`E` vs `R`):** reported only, per tag, at 1% and 5%. Held-out throughput and realised violation
   are reported, with the oracle sweep alongside.
5. **Shift tags:** coverage is gated only on unseen-workload tags. Design and hotspot tags report coverage and width.

Still to fix before registration: the coverage tolerance δ_cov (owner's bar; the draft proposes finite-group
sampling spread plus 3× the dry floor), the hotspot generator, and the offload mapping or its removal.

### Owner decisions, round 2 (26 Nov 2026, after the design consultation)

6. **`unseen-offload` dropped.** The G81d2 retire rate is instructions per cycle (median 0.0), not a power fraction.
   Rocket has no floorplan on `g71_3d`, and the three traces sit at a near-identical TPU/CPU ratio. No defensible tile
   mapping exists (§8 item 1's condition).
7. **Primary set: capture 5 new Embench programs.** `cubic`, `minver`, `nbody`, `primecount` and `st` were never
   captured. They run through G81b's Ibex TT flow and become the sealed unseen-workload tag on `g71` and `s2` (5 groups
   each). Caveat: these are soft-float programs on Ibex, so they are a somewhat different workload class.
8. **δ_cov (primary bar):** pass if `dwr_pool` coverage ≥ 0.90 − δ, with δ = sqrt(α(1−α)/K_test) + 3 × the dry
   `dwr_pool` seed SD of the matching stack, and the pass bar never below 0.75. A tag with fewer than 4 test groups
   (CVA6, 2) is report-only.
9. **Secondary bars** are registered with their own PASS/FAIL, outside the F46 verdict, in a separate README section
   ("Secondary checks, not part of the F46 verdict"):
   - (a) `dwr_gmax` and `act_class` coverage ≥ 0.90 − δ on unseen-workload tags;
   - (b) `dwr_pool` coverage ≥ 0.90 − δ on `unseen-design-ihp` and `unseen-hotspot`; a FAIL is stated in advance as
     a valid RQ3 finding;
   - (c) the held-out guard: E − R has a group-bootstrap 95% CI lower bound > 0 and is ≥ 3 × the dry SD; E's realised
     violation is ≤ target + 1.5 pp (1%) or + 2.0 pp (5%); and E's violation is ≤ R's + 0.5 pp.
10. **`unseen-hotspot` generator** (design, from the consultation; fixed in the registration before building):
    - 8 groups, the 20×20 CPU block split into 8 sub-zones of 5×10, × 20 cases = 160 cases, seed 4603;
    - buried `bot`: one rectangle of h, w ∈ [4, 8] cells centred in the group's sub-zone, holding 75% of
      CPU_BLOCK_W × U(0.9, 1.1); the remaining 25% is spread over the rest of the block, plus `dark`;
    - `top`: one rectangle of h, w ∈ [6, 12] cells, holding 75% of the TPU workload power; the remaining 25% is spread
      over the rest of the block.
    Total die power stays in g71's envelope; only the spatial concentration changes.

### Bar details, round 3 (28 Nov 2026; delegated by the owner, decided by triage of two reviews; `dry/bar-details.md`)

11. **Coverage statistic:** the equal-weight mean of the groups' covered fractions (the unit dwr_pool's guarantee is
    stated for). Pooled-over-cases coverage and the worst group are also reported.
12. **Seeds:** the dry fold seeds 0, 1 and 2 are pinned. Coverage, throughput and violation are the arithmetic means
    over the three seeds. δ keeps the owner's single-seed 3 × SD although the statistic is a 3-seed mean. This is the
    looser choice: unfloored, the g71 bar would be 0.755 with SD/√3 instead of 0.746. It is disclosed. √3 is not used
    because overlapping folds do not make the seeds independent.
13. **Bars per tag:**
    - g71_workload, s2_workload, g71_ihp and g71_cva6: 0.75 (the floor);
    - g71_hotspot (K = 8): 0.774.
14. **Control scope:** ctrl_median failing (< bar) is required on both workload tags, else INCONCLUSIVE. It is
    reported on every tag. On ihp or hotspot, a passing ctrl_median makes only that tag's secondary (b) INCONCLUSIVE.
    cva6 stays report-only. This resolves the conflict between §3's "every hold-out tag" and items 5 and 8.
15. **Secondary (a)** uses the stack's dwr_pool δ. **Secondary (c):**
    - applies to the two workload tags only, each judged on its own, at 1% and 5%;
    - T_lim is set from train+cal (70th percentile);
    - margins are chosen on train+cal out-of-fold predictions per seed and applied to the test predictions of the
      model fitted on all of train+cal;
    - E − R is the mean of seed-averaged per-case unthrottled shares;
    - its 95% interval comes from 10,000 whole-group bootstrap draws (rng 89, linear percentiles). With K = 5 there
      are 126 distinct multisets, which are not equally likely.

    Stated in advance: g71 at 5% almost surely fails "≥ 3 × dry SD" (0.053 against a dry 0.005). The oracle sweep is
    reported only.
16. **Never verdict inputs:** g71_ring, G109's own test split (scored as a disclosed continuity check) and the
    oracle guard. The §5 clause "improves worst-group coverage over pooled" is dropped, superseded by item 8.
17. **Hotspot top rectangle:** the centre is uniform over the block, shifted to fit inside it, with sides in [6, 12].
    This is implemented in `build_cases.py rect`.
18. **One run:** `run.py` writes its record to the fixed `record/gated`. A non-empty record refuses any further run.
    Every refusal or crash after start writes a FAIL record with `failed_control`.

### Capture feasibility for the 5 new programs (26 Nov 2026)

- **Source:** the pinned Embench checkout (`gates/g81b/ext/embench-iot`, HEAD `09c2ed8`) no longer has these programs.
  Upstream removed `cubic`, `nbody` and `primecount` in `1b2731f`, and `minver` and `st` in `4514138` (both 8 Mar
  2024, Embench 2.0 preparation). Sources are taken from git history without changing the pinned checkout:
  `cubic`, `minver`, `nbody` and `st` from tag `embench-1.0`, and `primecount` from `1b2731f^` (it is not in 1.0). They
  are copied to `gates/f46/sw_probe/src/`.
- **API:** all five implement the same `initialise_benchmark` / `warm_caches` / `benchmark` / `verify_benchmark`
  interface as the pinned `support/support.h`.
- **Build:** `gates/f46/sw_probe/build_probe.sh` with G81b's exact compiler line, pinned `support/` and `sw/` in
  `opentsense:g81b-cc`, at LSF 1. All five compile. Image sizes are 44464 (`cubic`), 9300 (`minver`), 10532 (`nbody`),
  482 (`primecount`) and 12168 (`st`) bytes, under the 240 KB limit (the linker assert holds).
- **Still to do before capture:**
  1. A dry simulation at LSF 1 per program, giving scale factors by G81b's rule (round(1e6 / cycles per iteration),
     at least 1) and `verify_benchmark` passing.
  2. A capture script that runs G81b's flow (windows, Verilator sims with VCD windows, OpenSTA power per window) on
     these five, with the same images and layout as `g109-ibex-tt`.
  3. A case builder (g84 `make_cases` conventions) for `g71` and `s2`, with the new tag sealed (`split = test`) and not
     scored before registration.
  Estimated compute: about 50 min heavy, scaled from `g109-ibex-tt` `timing.json` (9633 s for 21 programs).
