# F50: clock-gated CPU power levels and G110's estimators

**Verdict: PASS** (27 Nov 2026). Gating the Ibex die's clocks (emulated per cycle, flop and clock-tree gating) does
not change G110's estimator errors on the test programs at G84's CPU budget: every registered difference is within
+-0.013 K of zero, well inside the +0.03 K bar.

- **Registration:** [registration.md](registration.md) (queued `#438` before the run; bars approved by the owner 27 Nov)
- **Draft and dry run:** [draft.md](draft.md); `dry/summary-v2.json`, `dry/est-v1/summary.json`
- **Record:** [record/gated/result.json](record/gated/result.json), [record/gated/manifest.json](record/gated/manifest.json)
- **Command:** `bash gates/f50/gated.sh` (registration section 5, steps 1 and 2), one run
- **Cost:** 829 s wall for `run.py` (10 builds + 10 scoring units), 2.10 GB peak RSS (`result.json`); step 1
  (80 test windows) about 1.4-2.1 s per window in the log's first lines (`runs/gated.log`)

## 1. Control

| Check | Value | Pass |
|---|---|---|
| Pinned inputs (gating-v2.jsonl, TT result, G110 record) | sha match (checked in-run) | yes |
| Window rows complete (16 train/cal, 4 test programs) | checked in-run | yes |
| `ungated` test scores vs G110's record (4 estimators x peak/power x 2 stacks) | max diff 5.0e-14 (tol 1e-6) | yes |

## 2. Registered bar: `tree - ungated` peak error, test, primary die (bar <= +0.03 K)

Mean over the 4 test groups of each group's median; 95% group-bootstrap CI (10,000 resamples, seed 0).

| Stack / die | Estimator | Diff (K) | 95% CI | Met |
|---|---|---:|---|---|
| g71 / bot | ridge_map | -0.0039 | [-0.0179, +0.0068] | yes |
| g71 / bot | field_model | -0.0045 | [-0.0093, +0.0002] | yes |
| S2 / base | ridge_map | +0.0016 | [-0.0107, +0.0147] | yes |
| S2 / base | field_model | -0.0127 | [-0.0442, +0.0202] | yes |

Dry prediction (train CV): about -0.05 / -0.045 / -0.03 / -0.01 K. **Wrong in size:** the dry run's improvement
does not appear on test; the differences are near zero. The verdict is unchanged (PASS either way).

## 3. Reported, not gated

Budget arms scale the CPU budget by the train-median gated level: x 0.655 (`flop_budget`), x 0.401 (`tree_budget`).

| Stack | Estimator | `tree_budget - ungated` peak (K) [CI] | `tree_budget - ungated` power rel. [CI] |
|---|---|---|---|
| g71 | ridge_map | -0.066 [-0.110, -0.028] | +0.025 [+0.001, +0.061] |
| g71 | field_model | -0.055 [-0.085, -0.028] | - |
| g71 | bayes_ref | -0.539 [-0.631, -0.472] | +0.020 [+0.003, +0.044] |
| S2 | ridge_map | -0.263 [-0.489, -0.038] | +0.005 [+0.002, +0.008] |
| S2 | field_model | -0.271 [-0.502, -0.039] | - |
| S2 | bayes_ref | -0.343 [-0.887, +0.053] | +0.003 [+0.001, +0.007] |

A gated chip that draws 40% of the watts has smaller temperature rises, so errors in K fall; the relative power
error rises slightly (g71 ridge +0.025); a likely cause, unverified, is that the workload signal shrinks against
the fixed 0.1 K sensor noise.
The `average` baseline's power error rises in every gated arm (g71 tree +0.030 [+0.010, +0.052]). All contrasts are
in `record/gated/result.json` under `contrasts`.

## 4. What this means

G109/G110's ungated CPU maps do not flatter the estimators: emulated clock gating, which widens the power spread
across programs from 1.25x to 1.87x (dry), leaves their test errors unchanged at the same budget, and at a reduced
budget lowers errors in K at a small cost in relative power error. Part (b) (real clock-gate insertion) is a separate
gate, started 27 Nov 2026 on the owner's "do part b"; its status is in section 5 and it does not change this verdict.

Caveats: gating is emulated (per cycle from the VCD, without gate cells' own power, `draft.md`); 4 test groups, so
CIs are wide; the bar is a point difference.

Lints checked: A2, A4/L23, A9, A15, A16/A17, A25 (every number above is from `record/gated/result.json` or the
cited dry files), A26, L110.

## 5. Part (b): real clock gating (in progress, not registered)

Plan and checks: `real/draft.md`. No bars are set and no test program has been simulated or scored. Steps done:

| Step | Result | Source |
|---|---|---|
| 1. Synthesis with `INFER_CLKGATES=1` | 75 ICGs; 1,898 of 1,938 flops behind one, none with an unconnected enable | `real/runs/census-synth.json` |
| 2. Route, TT 1,400 ps | setup WNS +22.3 ps (G99 +20.0), TNS 0; the same 75 ICGs and 1,898 gated flops in `6_final` | `real/runs/route-compare.json`, `census-final.json` |
| | die 5,081 µm² (G99 5,887); clock-buffer area 148 vs 56 µm²; setup skew 125 vs 25 ps | `real/runs/route-compare.json` |
| 3. Smoke, crc32 and idle | first try: idle stopped early (exit 3, 18 of 39 windows), crc32 fine | `real/runs/smoke/sims.log` |
| | after the testbench fix: idle 370,965 cycles, 39/39 windows; crc32 983,657 cycles, 20/20 windows; both RESULT lines equal G109's | `real/runs/smoke2/sims.log`, `gates/g81b/runs/g109-ibex-tt/*/run.log` |

**Why idle stopped early.** Flops behind a clock gate never reset in simulation. The async-reset flop model resets
only on a falling reset edge, and G81b's testbench holds reset low from time zero, so there is none. Flops on the free
clock still reset because their clock ticks during reset; flops behind a closed gate don't, and Verilator starts them
at 0. On Ibex that left debug single-step on, so the sleep state woke at once. The fix is a testbench copy
(`real/tb/`) whose reset starts high and falls at 0.1 ns, with the same 5 reset cycles. G81b's own testbench is
unchanged (`gates/g81b/tb/`, last commit 11 Nov 2026).

**Control: the new testbench on G109's ungated netlist** (`real/control_tb.sh`, `real/runs/smoke2.log`). crc32 and
idle give the same RESULT lines and cycle counts as G109. Every activity-timeline row is byte-identical except row 0
(cycles 0–1,000, the reset), which differs by -56 and +5 toggles in two regions out of about 1.4–1.8 M. The first power
window starts at cycle 10,000, so no power window changes and part (a)'s G109 captures stand. The check was first
written as whole-file equality, which failed on row 0; it was narrowed on 28 Nov 2026, as dated in the script.

**Next:** train/cal captures, then a dry comparison with part (a)'s levels and the G110 estimators (draft steps 4–5).
Then bars from the owner. The smaller die and the 5x larger clock skew are differences in design, not only in gating
(A4, `real/draft.md`).
