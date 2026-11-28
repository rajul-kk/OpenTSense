# G79p: APOLLO-style regional power meter on the routed Ibex (draft, 22 Nov 2026)

Status: draft. Owner go-ahead 22 Nov 2026 ("go ahead and run it"). No bar is fixed; bars are the owner's after the
dry run. Test programs stay sealed.

## Question

Can a small set of individual gate-level signals, chosen on train programs only and combined with quantised linear
weights (the APOLLO recipe: Xie et al., MICRO 2021), predict per-region window power of the routed ASAP7 Ibex
better than the plain regional toggle counts G81b already records?

## Why this gate, and what it is not

- G79's first-choice activity channel was an APOLLO-style meter on long RTL runs. The RTL smoke failed on 20 Nov (the
  idle program traps), so G79 fell back to per-die rail telemetry. The meter itself does not need RTL: it needs
  per-signal toggles and true power per window, and G81b kept both for the routed netlist (419 windows: gate-level
  VCD, `gates/g81b/runs/main/<program>/wNNN.vcd`, plus per-instance OpenSTA power, `.../power/wNNN.txt`, 100%
  annotated, `gates/g81b/README.md`).
- **Coverage limit.** The 419 windows are stratum samples (20 per program, 39 for idle), not contiguous. G79's dense
  timelines have about 1,000 intervals per program (`runs/main/crc32/timeline.csv`: 984 rows, 20 VCDs), and their
  per-slot power between OpenSTA windows is G84's toggle-scaled model (G79 draft, "Dense truth limit"). So the meter
  can be built and scored here, but it cannot be run over G79's dense timelines: a toggle meter scored against a
  toggle-built truth would be circular, and re-simulating would not change that.
- **How it reaches G79.** G79p measures the meter's per-region error on held-out OpenSTA windows (bias, spread,
  cross-region correlation). G79 then uses that error as the observation model of a regional activity channel, as a
  reported arm beside the oracle-regional and rail-noise arms (G79 Amendment 3). G79p does not change G79's gated
  comparison.

## Data and populations (A4, A5)

- Splits: G84's `programs_by_split` (`gates/g84/dry/cases.json`, fingerprint against
  `gates/g84/record/result.json::case_set.sha256`). Train: 12 programs incl. idle (259 windows: 11 × 20 plus idle 39); cal: depthconv,
  slre, wikisort, xgboost (80 windows); test: matmult-int, md5sum, nsichneu, qrduino, sealed. The loader refuses
  test programs unless a sealed-run flag names the registration's sha256; the dry extraction skips them.
- Window identity: (program, window index, start cycle) from `gates/g81b/windows.py` outputs, carried through every
  stage.

## Labels (independent of the meter's inputs)

- Per-region window power = per-instance OpenSTA total power summed into the 4 × 4 placement grid with
  `opentsense.power.maps.tile_map` and G72's `ibex_loc.csv`, exactly as `gates/g81b/evaluate.py` does (reuse, A7).
- Checks before any fit (A2): instance sum equals the report's `Total` line within print rounding; the placed and
  missing instance counts equal G81b's; per-program region shares reproduce `gates/g81b/record/result.json`.
- Also a 2 × 2 quadrant label (G81b's QUAD map) and the die total, to report the meter at three resolutions.

## Candidate signals (features)

- Scope `tb.dut` only, 1-bit nets, deduplicated by VCD id code (Verilator aliases nets), constants dropped. The `tb`
  scope is excluded by rule: `rg*`/`rp*`/`tg*` are G81b's region toggle counters and `cyc`, `start_cyc`, `stop_cyc`
  and the markers leak program phase.
- Per window, per signal: value changes inside the window, excluding the initial `$dumpvars` dump. Measured parse
  cost on `crc32/w000.vcd` (79 MB): 1.7 s on the host, 36,427 distinct 1-bit `dut` ids (scratch timing, to be
  re-measured by the extractor and recorded with wall time and peak RAM, A10).
- Output: one sparse matrix per program (windows × signals) plus the signal table (id code, first name, alias
  count), each with sha256 in a manifest. Raw VCDs are never copied (31 GB stay in G81b).

## Meter fit (train only)

- Per region r: power_r ≈ b_r + Σ_s w_rs · toggles_s over a shared selected set S of N signals (APOLLO selects one
  set for the whole design; per-region weights).
- Selection: minimax-concave-penalty (MCP) regression as in APOLLO, with Lasso as a check; N in {8, 16, 32, 64}.
  N and the penalty are chosen by leave-one-program-out (LOPO) error on train. Weights then quantised to 8 and 4 bits
  (reported both).
- Sample size is the main risk: 259 train windows in 12 program clusters against about 36k candidates, and most
  programs are nearly flat within themselves (G81b: crc32 0.65% spread). The dry run reports LOPO error, the number of
  distinct programs each selected signal is active in, and selection stability across LOPO folds.

## Baselines and controls (all on the same windows)

| Name | What it is | Why |
|---|---|---|
| B0 constant | train-mean region power | floor |
| B1 regional counters | G81b's 16 region toggle sums (`timeline.csv` row of the window), per-region linear fit on train | the meter must beat what G84 already uses |
| B2 total toggles | sum over all `dut` signals, region shares from train mean | a one-number meter |
| C1 program permutation | meter inputs from a different program's window (same split), labels unchanged | must be much worse; a window-shift control is uninformative here because windows are non-adjacent samples of near-flat programs |
| C2 idle-phase shift | within idle only (39 windows across 20 phases), inputs shifted by one window | phase changes are real in idle, so a shift must hurt |
| C3 meter off | B0 | identical to B0 by construction; reported once |

## Outputs of the dry run (train + cal only)

Per resolution (region, quadrant, total): RMSE in mW and relative to mean region power, per program and pooled;
meter vs B1 paired difference per cal window; the error covariance across regions on cal (the observation model G79
will import); LOPO selection stability; cost.

## Owner decisions after the dry run

N and bit width for the record; the bar (e.g. meter per-region relative RMSE on held-out programs at most X and
better than B1 by at least Y with a paired test); whether the cal error model is good enough to import into G79.

## Lints checked

| Lint | What the design does |
|---|---|
| A2 | Labels reconciled against the report total, instance counts and G81b's recorded shares before any fit. |
| A3 | mW and the G81b 4 × 4 grid with `tile_map`'s row convention; converted once at load. |
| A4 | G84 splits; every arm and baseline on the same windows. |
| A5 | (program, window, start cycle) identity end to end. |
| A6/A7 | Labels reuse `maps.tile_map`/`read_locations`; extraction in the package (`opentsense/power/`), gate scripts thin. |
| A9 | One manifest: split fingerprint, signal table sha, label sha, N grid, seeds. |
| A10 | Parse cost measured on one window (1.7 s); the extractor records wall and RAM over all train/cal windows. |
| A14 | Records versioned under `gates/g79p/dry/record/`. |
| A16/A17 | Extraction fails and resumes per window. |
| A25 | Every number in the README cites its output file. |
| L56 | No random draws except LOPO order (deterministic) and C1's permutation (seeded child stream, recorded). |
