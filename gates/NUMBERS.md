# FYP gate numbers

Written 23 Nov 2026, on the owner's request to number the gates from 1. Each FYP gate (from 1 Nov 2026) has a
new number F1, F2, ... for write-ups and the thesis. Folders, code, record pins and commit messages keep the old
IDs, so every recorded verdict stays verifiable against its sha pins. F is used because the exploratory gates
(before 1 Nov) already use G1-G69. New gates take the next F number. Dropped or merged IDs (G76, G78, G79p, G80,
G82, G83, G86r, G88, G90) have none.

| New | Old | Folder | Date | Verdict | What |
|---|---|---|---|---|---|
| F1 | G70 | `gates/g70/` | 1 Nov | PASS | Tool image builds clean from scratch (two `--no-cache` builds, one smoke run) |
| F2 | G71 | `gates/g71/` | 1 Nov | PASS | The same YAML stack in 3D-ICE and PACT, 4 real-activity G38 draws … |
| F3 | G72 | `gates/g72/` | 1 Nov | PASS | The ported pipeline (ORFS-image cell models + scripted functional patch → Icarus … |
| F4 | G73 | `gates/g73/` | 2 Nov | PASS (bar (b) confounded) | Depth vs power in buried-die recovery (DFS ranking, 9 configurations) |
| F5 | G74 | `gates/g74/` | 2 Nov | PASS | Runaway criterion ρ(R·D) at the uncoupled point |
| F6 | G75 | `gates/g75/` | 2 Nov | PASS | Default vs real activity power (IHP ibex, cva6 kernels at FF) |
| F7 | G77 | `gates/g77/` | 12 Nov | FAIL on (a) and (b); (v1), (v2) hold | Regularisation-parameter rules for Tikhonov power recovery against the per-case oracle. Fresh case … |
| F8 | G77b | `gates/g77b/` | 13 Nov | PASS on (v1), (v2), (a) and (b) | G77's rules with the Tikhonov solve referenced to the training cases' mean … |
| F9 | G79 | `gates/g79/` | 23 Nov | PASS | Kalman (tau 40 ms, frozen modal-bank plant v2) vs quasi-static (sigma 6 … |
| F10 | G81a | `gates/g81a/` | 8 Nov | FAIL on (b); (a) and (c) PASS | Verilator gate-level windows (`--trace-underscore`, window runs end at the window end, backslash … |
| F11 | G81b | `gates/g81b/` | 9 Nov | PASS on (a), (b) and (c) | Whole programs on the routed ASAP7 ibex (Verilator, G81x hold testbench |
| F12 | G81c | `gates/g81c/` | 9 Nov | FAIL on (b), throughput clause only; (v) and (a) PASS | G44's phase structure with each active CPU tile running a real program |
| F13 | G81d | `gates/g81d/` | 10 Nov | INCONCLUSIVE on (v), conv only; (a) and (b) PASS | G51's Chipyard SoC (Rocket + Gemmini), three workloads looped without CPU checks … |
| F14 | G81d2 | `gates/g81d2/` | 10 Nov | PASS on (v), (a) and (b); conv's (v) narrow (+0.95%, bar 1%) | G81d re-run with G51's data layout kept (stamps on the stack |
| F15 | G81e | `gates/g81e/` | 16 Nov | INCONCLUSIVE | Interconnect energy model calibrated on random traffic |
| F16 | G81f | `gates/g81f/` | 16 Nov | FAIL | G81e with the energy model refitted on traffic varied in regime, density … |
| F17 | G81x | `gates/g81x/` | 8 Nov | PASS on (v), (a), (b) and (c) | Is G81a's gap the testbench's X injection? One statement changed |
| F18 | G84 | `gates/g84/` | 10 Nov | PASS on (v), (a), (b) and (c) | Benchmark scorer (`opentsense/bench/`) |
| F19 | G86 | `gates/g86/` | 17 Nov | FAIL on (c) | One failed sensor (ring-oscillator chips 6-15, each of 16 sensors in turn) |
| F20 | G86b | `gates/g86b/` | 19 Nov | PASS | G86's failed-sensor check after a per-chip offset calibration (`fault.offsets` on the cal … |
| F21 | G92 | `gates/g92/` | 4 Nov | FAIL on (a) only | Gate-level leakage library (every IHP cell and state re-solved in SPICE at … |
| F22 | G92b | `gates/g92b/` | 4 Nov | FAIL on (a), both kits; (b) and (c) PASS | G92 with every state planned from Liberty logic before SPICE |
| F23 | G92c | `gates/g92c/` | 5 Nov | FAIL on (a), all three kits; (b) and (c) PASS | Settled captured states, three-state outputs, 10 fF shunt, abort check |
| F24 | G92d | `gates/g92d/` | 7 Nov | FAIL on (a) for IHP and ASAP7 RVT; ASAP7 LVT PASS; (b) and (c) PASS on all three | Staged-continuation settling (flat to 0.5% or 2 pA by 1 s), seeded … |
| F25 | G92e | `gates/g92e/` | 13 Nov | PASS on (a), (b) and (c), all three kits | Stage current averaged over the last 10% of each stage, no unsolved … |
| F26 | G93 | `gates/g93/` | 18 Nov | FAIL on (b), S1 only | Three solvers on consumer stacks at 500 um with k(T) and 10% … |
| F27 | G93a | `gates/g93a/` | 7 Nov | PASS on (a), (b) and (c) | Three solvers (3D-ICE, PACT, HotSpot 7) and the extended stack format. Amendment … |
| F28 | G94 | `gates/g94/` | 20 Nov | PASS | Transients of three solvers (3D-ICE as shipped, HotSpot with C_FACTOR undone, PACT's … |
| F29 | G95 | `gates/g95/` | 13 Nov | PASS on (a), (b) and (c) | Runaway boundary on G92e's three ibex designs at the hot ambient (358.15 … |
| F30 | G96 | `gates/g96/` | 15 Nov | Valid after Amendment 1 (Ibex); run 1 INCONCLUSIVE | Glitch power missed by zero-delay activity, Ibex 1,400 ps |
| F31 | G97 | `gates/g97/` | 16 Nov | Valid; nominal-VDD maps stand | Static IR drop (OpenROAD PDNSim, FULL top-layer sources) on G99's Ibex at … |
| F32 | G99 | `gates/g99/` | 16 Nov | PASS (Ibex 1,400 ps, TPU 800 ps) | ASAP7 layouts re-closed at TT (the old ones missed their clocks at … |
| F33 | G100 | `gates/g100/` | 15 Nov | PASS (Ibex, TPU) | Activity windows and power maps regenerated on G99's Ibex layout at 1,400 … |
| F34 | G101 | `gates/g101/` | 15 Nov | PASS on (a), (b) and (c) | Certified spectral radius and the tiles that set the runaway margin, on … |
| F35 | G102 | `gates/g102/` | 16 Nov | PASS | estimator ranking holds under realistic sensors (trimmed BJT, ring oscillator, 1 K … |
| F36 | G103 | `gates/g103/` | 17 Nov | INCONCLUSIVE (ASAP7 RVT v1 at SS); IHP and ASAP7 LVT valid and pass (a) | Leakage margins at the SS/FF process corners (leakage only at the corner, … |
| F37 | G104 | `gates/g104/` | 18 Nov | PASS | sensors only outside the dense logic block (8 per die) |
| F38 | G105 | `gates/g105/` | 18 Nov | PASS | field model and joint calibration under spatially correlated sensor offsets (ring_osc, die-wide … |
| F39 | G106 | `gates/g106/` | 18 Nov | PASS | G102's harness with sensors simulated as circuits (ASAP7 ring oscillator, one-point trim, … |
| F40 | G107 | `gates/g107/` | 20 Nov | PASS on (a), (b), (c) | The buried die's sensor budget on G84's case set (G71 stack, CPU … |
| F41 | G108 | `gates/g108/` | 21 Nov | PASS on (a) and (b) | Buried die: two sensors outside G104's keep-out vs eight |
| F42 | G109 | `gates/g109/` | 23 Nov | PASS | Benchmark v2 case set (integrity gate) |
| F43 | G110 | `gates/g110/` | planned | | Learned vs classical on the frozen benchmark (plan rank 1b) |
| F44 | G85 | none yet | planned | | Coupling sweep on the frozen benchmark (bond resistance, micro-bump to monolithic-like) |
| F45 | G87 | none yet | planned | | Wrong thermal model: discrepancy and joint k + HTC calibration |
| F46 | G89 | none yet | planned | | Unseen workloads and designs: group-level conformal margins |
| F47 | G91 | none yet | planned | | Release check: clean machine, pip and Docker |
