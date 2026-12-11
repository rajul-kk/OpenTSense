# G109: benchmark v2 case set — PASS

Registered 23 Nov 2026 ([registration.md](registration.md)) and built the same day. The bars come from
[record/gated/check.json](record/gated/check.json) (`check.py`, exit 0); the sets are described in
`record/gated/{g71,s2,s4}.json`. The case files themselves (`runs/gated/*.npz`) stay on D: and are identified by sha.

## Verdict

| Bar | g71 | S2 | S4 |
|---|---|---|---|
| 1 Inputs are the inventory: pinned split, TT activity record, G100 TPU maps with totals within 1e-3 | PASS | PASS (no TPU) | PASS |
| 2 Populations: pinned split, train-only normalisation, no test program in train/cal, S4 all held out, `.npz` sha | PASS | PASS | PASS |
| 3 v1 path rebuilds G84's case set (`f5941ad7…`) | PASS (once, for the builder) | | |
| 4 Operator reproduces its PACT reference within 0.01 K | PASS | PASS | PASS |

**The prediction held:** PASS, with byte-identical shas to the dry build.

## The frozen sets

| Stack | Role | Cases (train/cal/test) | Field per die | Case set sha256 |
|---|---|---|---|---|
| g71 | seen stack (G84's 3D two-die) | 240/80/80 | 60 × 60 | `ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f` |
| S2 | seen stack (G93 HBM-like, 9 dies) | 240/80/80 | 22 × 22 (powered silicon) | `f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32` |
| S4 | held-out `unseen-stack` (G93 3-tier) | 0/0/400 | 15 × 21 (powered silicon) | `78c630bb897e9c31fb1ca9e402d75cfffe561b065c3a73e8ff3abd5497891b6d` |

**Inputs:**
- CPU activity is G81b's pipeline rerun on G99's TT-closed ibex at 1,400 ps. G81b's own bars pass there (lowest test
  Pearson 0.981), and mean dynamic power is 5.66-7.06 mW (`record/ibex-tt/result.json`).
- The TPU uses G100's TT W1-W3 maps.
- The split is G84's pin (12/4/4 programs), with normalisation over the 12 train programs only. This fixes the G84
  disclosure.
- Eight uniform sensors per die, σ = 0.1 K.

## What is not in this gate

- **Absolute power scale:** block powers keep G71's or the G93 stack's absolute budgets. The TT maps change the
  spatial shares and the power relative to other programs, not the stack totals (draft, "Builder v2, step 1").
- **Later amendments:** G106 sensor profiles, 4/16-sensor and keep-out layouts, and transient cases are dated
  amendments before the 15 Jan freeze. S3 was dropped (D4).
- **Planned but not built here:**
  - cva6 `unseen-design` cases (D3, G75's FF maps) are a dated amendment before the freeze, checked by the same bars.
  - The swapped-stack set (D7) is built in the G109 amendment (`amend_cases.py`, `amend.md`) and scored in G110.
- **For G110, not this case set:**
  - S4 has no training cases on its stack, so `bench/score.py` cannot score it yet. G110 defines unseen-stack scoring.
  - S2's seven DRAM dies count as buried but carry only scaled nominal power, so G110 reports per named die.
- **Provisional choices:** D1-D8 stand under the owner's go-ahead; the protocol's "median
  difference" wording is still open for the student.

## Code audit (23 Nov, after the gated build)

An audit of the code found two places where the registered `check.py` checks less than its bars say:
- bar 3 trusts `v1.json`'s sha without loading `v1.npz`;
- bar 2 on g71/S2 checks only that no test program is in train or cal, not that every split equals the pin.
Both stronger checks were run read-only on the gated files afterwards and hold (`dry/stronger-checks.json`). The
verdict stands. The checker itself is unchanged here; its fix is a dated amendment together with cva6.

`make_cases.py` was refactored (shared SuperLU settings, one bin/sensor path for all stacks, budgets by die name). All
four case sets rebuilt byte-identical (`dry/rebuild-*.json`): v1 `f5941ad7…`, g71 `ad8dcd19…`, S2 `f5e8caf0…`, S4 `78c630bb…`.

## Cost

Under 2 min on the host (48, 20 and 49 s). Before that, the TT activity rerun (9,633 s, one heavy slot) and two
operator captures (Docker, about 1 min).
