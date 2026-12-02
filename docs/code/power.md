# `opentsense/power/` code notes

Moved from the docstrings on 24 Nov 2026; the code keeps a one-line summary of each.

## `opentsense/power/asap7_models.py`

### Module

Icarus-ready ASAP7 functional cell models, built from the pristine files shipped in the ORFS image.

The library models feed every flip-flop through `delayed_*` wires that only the specify block's timing checks
drive, so with the specify blocks gone (Icarus, zero delay) the core stays at X. The patch removes the specify
blocks and the `delayed_*` declarations and wires each `delayed_X` back to pin X. LVT and SLVT copies are the
same models with the cell suffix renamed (_R -> _L, _SL); they drop the UDP primitives, which the RVT files
already define.
Usage: python -m opentsense.power.asap7_models <pristine stdcell dir> <out dir> [R L SL]

## `opentsense/power/cache.py`

### Module

Memory hierarchy in front of the DRAM die (G81e step 2): CPU requests -> DRAM transactions.

A request trace is four equal-length arrays: cycle, port ("I" instruction fetch or "D" data), we (write enable) and
addr (byte address). Two hierarchies (G81e draft):

- H1: separate I- and D-caches, set-associative with LRU replacement, write-back and write-allocate. A miss fetches
  its whole line; evicting a dirty line first writes it back. Both become line-sized DRAM transactions.
- H0: no cache. Every request is one DRAM transaction of the request's own size; an upper bound on traffic.

Transactions keep the cycle of the request that caused them, in trace order (a write-back before the fill that evicted
it). Lines still dirty at the end of the trace are not written back; `Stats.dirty_at_end` counts them.

## `opentsense/power/dram.py`

### Module

Parametric power map for a DRAM die in an HBM-style stack (G93a). Not derived from a DRAM design: there is no open
HBM layout or power model to run, so this is a stated assumption, not a measurement.

Layout (die-local, rows = y from the die's lower edge): a central horizontal TSV/IO strip, with banks on either side
in a regular grid of `banks` = (rows, columns), separated by `gap` cells of periphery.
Power = background (refresh, leakage, periphery; spread uniformly over the die)
      + activation/read/write power, split over the banks by an access mix
      + TSV/IO strip power (data movement through the stack).
Totals are inputs. For scale, Thermo's datasets cap memory dies at 2-8 W/cm^2 and cite typical HBM3 die power density
of about 0.1-0.5 W/cm^2 (Thermo docs/assumptions.md); a registration must fix the values it uses.

### `die_map`

(ny, nx) power map in W. mix: per-bank share of active_W (sums to 1); default: Dirichlet(2) draw from `seed`,
i.e. uneven but not single-bank traffic.

### `window_maps`

(nw, ny, nx) power maps in W from per-window memory energies (G81e: `power.dramenergy.windows`).

bank_J (nw, nb): each bank's energy in each window (commands plus its share of background), spread evenly over
that bank's area; io_J (nw,): interface energy, spread over the TSV/IO strip; window_s: window length in seconds
(a number or one per window). The default `banks` gives 8 banks, as in LPDDR4. Periphery cells get no power:
the energy model has no term for them.

## `opentsense/power/dramctl.py`

### Module

DRAM controller for the memory die (G81e step 3): DRAM transactions -> a timed command trace for DRAMPower.

A small in-order, open-page controller. Each transaction (`power.cache.Txn`) becomes one or more bursts; a burst to a
closed bank gets ACT first, a burst to another row in an open bank gets PRE then ACT. All-bank refresh (PREA, then
REFA) is issued every tREFI, also through idle stretches. Times are DRAM clock cycles; the CPU clock converts with
`cpu_ghz`.

Address map (row:bank:column, as in the G81e draft): a row holds nbrOfColumns x width bits; consecutive rows of the
address space rotate over the banks. `bank_salt` XORs a hash of the row into the bank index (the draft's bank-hash
seed for the noise floor); `ref_phase` offsets the first refresh.

Every timing rule is a minimum gap between two commands, defined once in `gaps`. The scheduler issues each command
at the earliest time the gaps allow; `check` replays the trace through its own bank-state machine and tests every
gap, independently of how the scheduler chose its times (G81e bar (v2)). Refresh may be postponed by up to
8 x tREFI under JEDEC; the checker allows that and the scheduler never needs it.

### `gaps`

Minimum gaps in clock cycles, named "<first>_<then>" (same bank for act_col, act_pre, rd_pre, wr_pre and
pre_act; any bank otherwise). Write-to-read and write-to-precharge carry the extra clock of JEDEC LPDDR4, as
DRAMSys's CheckerLPDDR4 does (tWRRD = WL + tCK + BURST + tWTR; its tWRPRE and tRDPRE add 2 more clocks and subtract
6 for its multi-cycle command timing, which a one-timestamp trace does not model). Read-to-write is the JEDEC form
RL + BL/2 + tDQSCK + tWPRE + 1 - WL, with tDQSCK from the memspec.

### `Trace.csv`

DRAMPower command trace in G50a's format: time,cmd,0,0,bank,row,col[,data]. Toggle-rate modelling is off
in G50a's config, so RD/WR carry an all-zero data word of one burst.

### `schedule`

Command trace for transactions `txn` (power.cache.Txn), served in order. `end_cycle` (CPU cycles) extends the
trace, with its refreshes, to the end of the program so that idle time is counted.

## `opentsense/power/dramenergy.py`

### Module

Memory-die energy per time window and bank from a DRAM command trace (G81e step 4).

DRAMPower reports energy for a whole trace. Its core model is linear: each command type costs a fixed energy, and
background energy accrues per cycle, split by whether the device is active (any bank open, or an all-bank refresh in
its tRFCab; shared by the device) or precharged (booked per bank). The interface draws energy every cycle (clock and
command bus) plus per command and per data burst. Both facts were found by fitting DRAMPower 6.3.1 runs (11 Nov):
an idle trace with refreshes only has active background equal to (refreshes x tRFCab) x the per-cycle rate.
This module fits those coefficients once from DRAMPower runs
(`fit`) and then splits any trace into windows from its counts and durations (`windows`), which DRAMPower cannot do
without one run per window. `features` and `predict_totals` let a caller check the fitted model against DRAMPower on
traces it was not fitted on. Precharges are counted per bank actually closed (a PREA counts once per open bank).

The trace is `power.dramctl.Trace`; times are DRAM clock cycles, and its memspec gives the bank count and tRFCab.

### `_open_intervals`

Per bank, the (start, end) cycles it is open, and every precharge of an open bank as (time, bank, by PREA). PRE and
PREA both count once per bank they close; the trace's END closes anything still open without a precharge.

### `_overlap`

Cycles each [edges[i], edges[i+1]) window overlaps a list of disjoint intervals: the difference of the
covered length up to each edge (prefix sums, O(intervals + windows) memory).

### `features`

Counts and durations per window (rows) and bank. With edges=None, one window covering the whole trace. Each
REFA keeps the device in active background for the trace's tRFCab.

### `_energy`

Core energy per window and bank (nw, nb) without the shared active background, that background (nw,), and
interface energy (nw,).

### `fit`

Least-squares coefficients from DRAMPower runs: [(trace, DRAMPower JSON dict)]. Returns (Model, residuals),
where residuals gives each output field's largest relative error over the runs.

### `windows`

Energy (J) per window: 'bank' (nw, nb) core energy booked to each bank, 'io' (nw,) interface energy, 'total'
(nw,), and their DYNAMIC parts 'dyn_bank' (nw, nb) and 'dyn_io' (nw,). Shared active background: the time some
bank is open is split by each bank's open time; the time only a refresh holds the device active is split evenly
over all banks (an all-bank refresh works every bank).

### `predict_totals`

Whole-trace prediction in DRAMPower's terms, for checking a fitted model: per-bank core (without the shared
active background), the shared active background, interface dynamic energy and the total.

## `opentsense/power/leak.py`

### Module

Cell leakage against temperature from ngspice and the models in the image, as in G53 (IHP PSP103) and G41 (ASAP7 BSIM-CMG).
Usage: leak.py <ihp|asap7> <out.json> [tt|ss|ff]   (process corner; tt as G53/G41, ss and ff for G103)

### `_failed`

A failed case: {'failed': text, 'outcome': why}. `why` is 'aborted' (abort text or a stopped transient), 'missing'
(too few measurements) or, from estimate.sensor_spice.ring, 'unsettled' (an oscillation whose period is still
changing); every consumer tests only for the 'failed' key. Shared with estimate.sensor_spice.

## `opentsense/power/leaklib.py`

### Module

Leakage-only Liberty generator: re-solve every leakage state of every cell in ngspice at several temperatures and
write one .lib per temperature, identical to the shipped file except the leakage values (G92, generalised in G92b).

Each state is planned from the cell's own Liberty logic before any SPICE run:
- its input levels are the pins it names (unnamed inputs are held low);
- a cell with an ff, latch or clock-gate statetable has one stored value s; the state's named outputs, evaluated with the
  output functions, say which s it needs, and an active clear/preset or an open latch forces s;
- a state that no s satisfies, or whose s contradicts a forced s, cannot be held by the circuit. It is classed
  `unreachable`, and takes the leakage of the state the circuit does hold at the same inputs (G92b registration);
- a state that leaves s free (outputs do not depend on it) is solved at s = 0 and s = 1 and averaged (`free`);
- a sum-of-products state is expanded into its minterms over the pins it names; its value is the mean over the
  reachable minterms.
s is set by a capture sequence, then held. Every output pin is measured over the window and checked against the
planned level within 10% of VDD, so a state that was not reached is detected, not mis-measured.

Usage (inside the OpenTSense image): leaklib.py <kit> <out dir> <jobs> <shipped .lib[.gz]> [more libs...]
Writes <out dir>/leak_states.json and <out dir>/<lib stem>_<T>C.lib for every lib and T in TEMPS.

### `ngspice`

As leak.ngspice, but one solver thread per job: ngspice's default worker threads busy-wait, and many parallel
jobs then starve each other (G92 Amendment 4). Results are unchanged. `keep`: files the run writes, returned as bytes.

### `plan`

One product state -> list of solve plans (1, or 2 if the stored value is free) and flags.
A plan: dict(F=input levels, s=stored value or None, forced=bool, expect={out pin: level}, ic={inout pin: level}).
G92c: an output whose three_state expression is true at F is high-impedance. It has no planned level, is left
floating (the isolated cell's own DC level), and is not checked; the plan is flagged `hiz`.

### `settle_deck`

Settling, at temperature t with every input constant at its final level.
mode 'cont': continue the transient from `last` (.ic, uic) for `span` = (length, maximum step) s, default CONT; with no
             edges left the step may grow to the maximum.
mode 'op':   DC solve with every node seeded (.nodeset) from `last`. G92c used its solution as the state's value; G92d keeps
             it only as a cross-check, because seeded DC can land on the other stored value of a bistable cell (G92c).

### `raw_tail_current`

Binary ngspice raw file -> time-weighted mean of the supply current over the last `frac` of the run (trapezoids,
clipped at the window start), or None if the file has no supply current. frac = 0: the last point.

### `write_lib`

Shipped text with every non-VSS leakage value of every CELL_SOLVED cell replaced by the SPICE value at T. Every other
cell (SKIPPED, KEPT_SHIPPED) is written with its shipped values; main() lists them, so none is kept silently.

## `opentsense/power/maps.py`

### `tile_map`

Sum column `col` of each instance into a (ny, nx) map (rows from the die's lower edge).
Instances without a location (hierarchical modules, whose children are listed and placed) are skipped and counted.

## `opentsense/power/meter.py`

### Module

APOLLO-style linear power meter: shared signal selection, per-output refit, weight quantisation.

Selection follows the shape of APOLLO (Xie et al., MICRO 2021): a sparse linear model on per-signal toggle counts,
one signal set for the whole design. APOLLO uses a minimax-concave penalty on one output; here the outputs are the
per-region powers and the shared support comes from the multi-task Lasso (l2,1 penalty), so every region reads the
same N signals. Weights are then refitted by least squares on the raw counts and quantised per output.

### `select_shared`

Pick n columns of X for all outputs Y (n_samples, n_outputs) with the multi-task Lasso path.

Walks the path from the largest penalty down and returns the first n columns to enter, ties within one step
broken by the l2 norm of their coefficient row. Raises if the path never reaches n active columns.

## `opentsense/power/pdnsim.py`

### Module

OpenROAD PDNSim output files.

    voltages(path, worst) -> {instance: its worst terminal voltage}

The voltage file (`analyze_power_grid -voltage_file`) is CSV: Instance, Terminal, Layer, X location, Y location,
Voltage, one row per terminal. G97's evaluate.py carries its own copy of this reader (a frozen gate script).

## `opentsense/power/sdc.py`

### Module

Clock facts from a layout's own SDC (ORFS 6_final.sdc, ASAP7: times in ps), for the testbench (lint L6).
Only the command forms ORFS writes are read; any other option, a value list, or a period too short to be in ps is
refused rather than guessed (L5).

### `half_ps`

Half the clock period in whole ps (the testbench toggles the clock every half period). Only clocks on a port
count: ORFS adds a virtual vclk_* with the same period.

### `input_ps`

When inputs reach the core, as signed off: the input clock's latency + the largest input delay, rounded up.
The input clock is the one every set_input_delay names: ORFS's virtual vclk_*, with the port clock's period and
not propagated. With no set_clock_latency on it its latency is 0, the SDC default STA used (decision 10, G96 TPU).
Driving inputs on the ideal edge of the propagated clock instead races the clock tree (G96).

## `opentsense/power/vcdtoggle.py`

### `parse_vcd_header`

Return deduplicated 1-bit signals under `scope` in first-seen order.

Every signal outside `scope` (e.g. testbench counters/markers in `tb` or `$rootio`)
and every multi-bit variable is excluded. Aliased 1-bit variables sharing a VCD id
code are merged, keeping the first hierarchical name and counting all aliases.

### `count_toggles`

Count 0/1 value changes and x/z value changes per signal id in one binary pass.

Excludes both explicit `$dumpvars ... $end` blocks and the initial timestamp dump
(e.g. Verilator's first `#<t0>` block or IEEE-1364 `#0` dump). Raises ValueError on
malformed lines or non-monotonic timestamps.

Returns:
    (counts, xz_counts): pair of 1-D uint32 arrays aligned with `ids`.

## `opentsense/power/workloads.py`

### Module

Workloads for the ASAP7 ibex and TPU power runs: host reference results, TPU stimulus, and output checks.

ibex programs (rv32imc, built from gates/g72/inputs/ibex_sw) write a checksum to 0x8000 and set the done flag at 0x8004;
`ibex_expected` recomputes each checksum on the host with the same 32-bit arithmetic as kernels.c.
The TPU testbench streams one 130-bit word {w_valid, w_data, a_valid, a_data} per cycle and logs every result row;
`tpu_stimulus` makes the stimulus and the reference rows (8x8 int8 tiles, numpy seed 36).

### `tpu_stimulus`

Writes stim_<kind>.hex and ref_<kind>.json. W1 dense random int8, W2 NN-like (50% sparse non-negative
activations), W3 idle (all zero). The generator is shared and drawn in this order, as in G36.

## Notes moved from code comments (24 Nov 2026)

### `opentsense/power/dramenergy.py`

- **`PER_BANK`**: Each energy term is a Model coefficient times the trace feature of the same name. Core terms, booked per bank: DRAMPower's per-bank output field -> term. refa and closed are per device (every bank gets the device's count).

### `opentsense/power/leak.py`

- **`ABORT`**: An aborted analysis prints zeros for its measurements, which a count of measurements alone accepts (leaklib found this in G92c). Any abort text now fails the case; a transient also fails if it stopped at its first point ("No. of Data Rows : 1", LVT AOI311xp33 in G92c). The op analyses (ASAP7) legitimately print one data row, so that clause applies to IHP only.

### `opentsense/power/leaklib.py`

- **`asap7`**: node shunt: no DC current; lets the transient pass clock edges. 1 fF in G92b; 10 fF in G92c, where 1 fF still let 24 states (large clock gates, SDFHx4/SDFLx4, some latches) stop. G92c showed the shunt does move constant-input states by 0.1-1% at 25 C (deep stacks: the 25 C solve is ill-conditioned), so it is kept at 10 fF and G92d's regression is against G92c.
- **`STAGES`**: G92d: the continuation runs in stages ending at these times after the capture (s), each stage continuing from the last one's end with a maximum step of 1/100 of its length. The state is settled at the first stage end whose supply current is within FLAT of the current one decade earlier; its value is that current. Not flat by the last stage: the plan fails.
- **`TAIL`**: G92e: a stage's current is the time-weighted mean of i(vdd) over the last TAIL of the stage (at least 10 solver steps, as the maximum step is 1/100 of the stage), not its last point. The last point of a Gear transient at large steps carries step-to-step noise of a few pA (G92d: SDFHx3 alternated by about 2 pW at 25 C). The .ic seeds and the level check still use the last point. TAIL = 0 is G92d's last-point value.
