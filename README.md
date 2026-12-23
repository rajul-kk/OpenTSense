# OpenTSense

Open testbed for recovering per-die power and temperature in 2.5D/3D chip stacks from a few on-chip sensors.

A stack of dies hides the lower ones: you can read a handful of temperature sensors, but you want the whole
temperature field of every die, and the power that caused it. OpenTSense simulates stacks where the answer is known,
lets estimators see only the sensor readings, and scores how close they get.

![One G84 test case: true temperature rise, the field_model estimate and its error, for both dies](docs/figures/g84_case.png)

*A two-die stack with real program activity: the median test case (by buried-die peak error) of the G84 case set,
`field_model` estimator, 8 sensors per die (white dots), 0.1 K noise. Temperatures are rises above ambient.*

Contents: [The flow](#the-flow) · [Install](#1-install-python-only) · [Case sets](#2-get-a-case-set) ·
[Scoring](#3-score-the-estimators) · [Results](#4-read-the-results) · [For coding agents](#for-coding-agents) ·
[Repository](#repository)

## Words used here

| Word | Meaning |
|---|---|
| Stack | The dies and the layers around them (bond, spreader, cooling), described in one YAML file |
| Tile | One cell of a die's `ny x nx` grid; power and temperature are maps over tiles |
| Response matrix `R` | Temperature rise at every tile for 1 W in each power bin (a block of tiles). Temperatures are linear in power, so `T = R · P` |
| Case | One power pattern, its true temperatures and the noisy sensor readings |
| Case set | One `.npz` file of cases split into `train`, `cal` (calibration) and `test`, plus the sensor sites |
| Estimator | A method that learns from the `train` cases, then sees only the readings (and `R`) of the others |
| Gate | A registered experiment: set-up and pass bar written down before the run that decides it (`gates/`) |

## The flow

```mermaid
flowchart TD
    rtl["Chip design (RTL)"] -->|"ORFS, simulator, OpenSTA<br/>(Docker)"| pmap["Power maps per die"]
    own["Your own power numbers"] --> pmap
    yaml["Stack YAML"] --> solve["Thermal solve<br/>(Python or Docker)"]
    pmap --> solve
    solve --> cases["Case set .npz<br/>T, P, R, readings, splits"]
    cases -->|opentsense-score| res["result.json<br/>per_case.npz<br/>manifest.json"]
    cases -->|opentsense-batch| tab["table.csv"]
```

Which way to go in:

```mermaid
flowchart TD
    q{"What do you have?"}
    q -->|"Nothing yet"| a["Install, run the example<br/>(step 1)"]
    q -->|"A case set .npz"| b["Score it (step 3)"]
    q -->|"A stack"| c["Build a case set<br/>(step 2, Python)"]
    q -->|"RTL and a PDK"| d["Make power maps<br/>(step 2, Docker)"]
    q -->|"A change to test as<br/>a claimed result"| e["Register a gate<br/>(For coding agents)"]
    a --> c
    d --> c
    c --> b
```

| Needs only Python | Needs Docker |
|---|---|
| Stack files, the built-in thermal network solver, electrothermal loop, estimators, scoring | Place and route (ORFS), gate-level power (OpenSTA), leakage from SPICE (ngspice), 3D-ICE, PACT, HotSpot |

## 1. Install (Python only)

Python 3.10 or newer. An editable install needs `pip >= 21.3`, so upgrade pip in an older virtual environment first.
From the repository root:

```bash
python -m pip install -U pip
pip install -e .[dev,learned]     # learned: scikit-learn, for the bayes_lw and mlp estimators (use a version below 1.7)
```

Check it, in about a minute:

```bash
python -m opentsense.examples.runaway_margin
python -m pytest tests/test_bench.py tests/test_report.py tests/test_batch.py tests/test_network.py
```

The example solves the leakage-temperature loop on one shipped case and should end with
`runaway at 4.50x the real leakage (G95: 4.50x)`.

The full suite (`python -m pytest`) does not pass in a fresh clone: some tests read gate run folders that are not in
git, and some need Docker.

## 2. Get a case set

**The case sets the gates score are not in git** (only their hashes and records are). `scripts/build_cases.py` rebuilds
the G109 sets, but it reads run outputs of G71 and G81b that are not in git either. So in a fresh clone, build your
own.

### From your own stack (Python only)

Write a stack file by hand (format and example in [docs/code/stack.md](docs/code/stack.md); more in `configs/stacks/`)
or generate a two-die stack:

```bash
python -m opentsense.stack.gen my_stack.yaml --name mine --grid 30 --top-um 100 --bot-um 50 --bond-um 10
```

There is no command that turns a stack into a case set; it is a short script. Save this as `make_cases.py`:

```python
"""Build a case set from a stack YAML. Usage: python make_cases.py <stack.yaml> <out.npz>"""
import sys

import numpy as np

from opentsense.bench.cases import CaseSet
from opentsense.estimate.placement import uniform_grid
from opentsense.stack import model
from opentsense.thermal import network

stack = model.load(sys.argv[1])
(nx, ny), dies = stack.grid, [d.name for d in stack.dies]
D, B, NOISE_K = len(dies), 4, 0.1                  # B x B power bins per die

# Response matrix R: temperature rise everywhere for 1 W spread over one power bin.
net = network.Network(stack)
bin_of = (np.arange(ny) * B // ny)[:, None] * B + np.arange(nx) * B // nx
unit = np.stack([(bin_of == b).ravel() / (bin_of == b).sum() for b in range(B * B)], 1)
tiles = net.tiles()                                # node of every die cell, die by die
rhs = np.zeros((net.n, D * B * B))
for d in range(D):
    rhs[tiles[d * nx * ny:(d + 1) * nx * ny], d * B * B:(d + 1) * B * B] = unit
R = network.factor(net.matrix()).solve(rhs)[tiles].T.reshape(D * B * B, D, ny, nx)

# Power per case in W, shape (cases, dies, bins). PLACEHOLDER random numbers: put your own here.
rng = np.random.default_rng(0)
group = np.repeat(np.arange(20), 10)               # 20 workloads, 10 cases each
P = rng.uniform(0.05, 0.4, (20, D, B * B))[group] * rng.uniform(0.8, 1.2, (len(group), D, B * B))

T = np.tensordot(P.reshape(len(P), -1), R, axes=1)  # rise above ambient, K
r, c = np.divmod(uniform_grid((ny, nx), 8, offset=0.5), nx)
sensors = np.array([(d, i, j) for d in range(D) for i, j in zip(r, c)])   # (die, row, col), 8 per die
readings = T[:, sensors[:, 0], sensors[:, 1], sensors[:, 2]] + rng.normal(0, NOISE_K, (len(T), len(sensors)))
split = np.where(group < 12, "train", np.where(group < 16, "cal", "test"))

cs = CaseSet({"T": T, "P": P, "R": R, "readings": readings, "sensors": sensors, "noise_K": NOISE_K,
              "split": split, "group": np.array([f"w{g}" for g in group]),
              "tag": np.where(split == "test", "unseen-workload", "seen-group"),
              "dies": np.array(dies), "buried": np.arange(D) > 0,
              "cell_um": stack.size_um[0] / nx, "stack_id": stack.name})
cs.save(sys.argv[2])
print(f"{cs.N} cases, dies {dies}, peak rise {T.max():.1f} K -> {sys.argv[2]}")
```

```bash
python make_cases.py my_stack.yaml mine.npz     # prints: 200 cases, dies ['top', 'bot'], peak rise ... K
```

In: a stack YAML and your power per die and bin. Out: `mine.npz`. To make it yours:

- **Power.** Replace the random `P`. `row` counts up from the die's lower edge. A `group` (one workload) must stay in
  one split; `CaseSet` refuses it otherwise.
- **Sensors and noise.** Replace `sensors` with any `(die, row, col)` list; other placement methods are in
  `opentsense/estimate/placement.py`, sensor error models in `estimate/sensor.py`.
- **Maps finer than the bins.** Solve `T` from the full maps and keep `P` as the bin totals. `bayes_power` then carries
  the error of the binned model.
- **Limits of this solver.** Steady state, one heat sink, constant conductivity. It was checked against PACT on two
  stacks (gate F78, [gates/f78/README.md](gates/f78/README.md)).

The full case-set format is in [docs/code/bench.md](docs/code/bench.md).

### With the Docker solvers

Build the tool image once (long: it compiles the solvers and device models):

```bash
scripts/build_image.sh opentsense:dev
```

To take `R` from PACT instead, replace the block from `net = ...` to `R = ...` in `make_cases.py` (keep `bin_of` and
`unit`) with:

```python
from opentsense.thermal import response
blank = np.zeros((ny, nx))
basis = [{n: unit[:, b].reshape(ny, nx) if n == d else blank for n in dies} for d in dies for b in range(B * B)]
R = response.build(stack, basis, "pact_work")
```

and run it in the image (on Git Bash, prefix `MSYS_NO_PATHCONV=1`):

```bash
docker run --rm -v "$PWD:/work" -e PYTHONPATH=/work opentsense:dev python make_cases.py my_stack.yaml mine.npz
```

`opentsense.thermal.run` also runs 3D-ICE (the only solver here for a second heat sink or a cold plate) and HotSpot (a
cross check): [docs/code/thermal.md](docs/code/thermal.md).

### Power maps from a real design (Docker)

| Step | How | In → out |
|---|---|---|
| Place and route | `scripts/orfs_flow.sh asap7 ibex out/ibex` | An ORFS design → `out/ibex/` with the routed design, `inst_loc.csv`, `power.txt` (default activity) |
| Real activity (VCD) | **No single command.** Gate-level testbenches: `opentsense/power/tb/`; worked runs: `gates/g72/`, `gates/g81b/` | Netlist, programs → VCD |
| Power per instance | `opentsense/power/vcd_power.tcl` in the ORFS image (ASAP7; variables in its header) | Routed design, VCD → report |
| Map to tiles | `opentsense.power.maps`: `read_power`, `read_locations`, `tile_map` | Report, `inst_loc.csv` → `(ny, nx)` map in W |
| Leakage against temperature | `opentsense/power/leaklib.py` in the tool image ([datasheet](docs/leaklib/DATASHEET.md)) | Liberty, SPICE models → one Liberty per temperature |
| Memory dies | `opentsense/power/dram.py` (parametric) | Watts per bank and strip → map |

Details: [docs/code/power.md](docs/code/power.md), and every tool with its status in [PIPELINE.md](PIPELINE.md).

## 3. Score the estimators

```bash
opentsense-score mine.npz --out results/mine
```

In: one case set. It fits each estimator on `train`, predicts `test`, and prints one line per estimator with the peak
temperature error of each die. Out, in `results/mine/`: `result.json`, `per_case.npz`, `manifest.json`.

| Option | Default | |
|---|---|---|
| `--estimators a,b` | `average,field_model,bayes_power` | See the table below |
| `--split` | `test` | Which split is scored |
| `--n-boot` | `10000` | Bootstrap draws for the comparisons |

| Estimator | Gives | Needs in the case set |
|---|---|---|
| `average` | The training mean; the baseline to beat | `T` |
| `field_model` | Temperature from a Gaussian model of the training fields | `T` |
| `bayes_power` (also `bayes_ref`, `bayes_lw`) | Power per bin, and temperature through `R` | `P`, `R` |
| `ridge_gcv`, `ridge_upre`, `ridge_dp`, `ridge_lc` | Power by Tikhonov (regularised) inversion | `P`, `R` |
| `ridge_map`, `mlp` | A learned map straight from readings to temperature (and power) | `T` |
| `inverted` | Deliberately wrong; a control that must score worse than `average` | `P`, `R` |

`bayes_lw` and `mlp` need scikit-learn. Large grids are slow for `field_model`: a 60 x 60 two-die set takes over a
minute, a 30 x 30 one seconds.

To fit once and score several case files (same stack, sensors, dies, grid and `R`) into one table:

```bash
opentsense-batch train.npz a.npz b.npz --out results/batch --estimators average,field_model,bayes_power
```

`table.csv` has one row per file, tag, die, estimator and metric. Without `--estimators` it runs every estimator,
including the slow MLP. It refuses a file whose test groups were training groups unless you pass `--seen-groups`.

## 4. Read the results

`result.json` → `estimators.<name>.summary.<die>.<tag>.<metric>`, where `tag` is `all` or a case tag such as
`unseen-workload`. Each entry is `mean_group_median`, `mean_group_p90` and `groups`: the median (or 90th percentile)
within each group, averaged over groups, so every workload counts once.

| Metric | Lower is better for |
|---|---|
| `peak_err_K` | Error in the die's hottest temperature |
| `rmse_K` | Error over all tiles |
| `max_err_K` | Worst tile |
| `peak_rel` | Peak error as a share of the true peak rise |
| `hotspot_um` | Distance between the true and estimated hottest tile |
| `pow_rel`, `total_rel` | Error in the binned power, and in the die's total power (only for estimators that return power) |

`comparisons` holds each estimator minus `average` on `peak_err_K` and `rmse_K`, with a 95% interval: an interval
wholly below zero means it beats the average. With few test groups the intervals are wide. `per_case.npz` has every
metric per case (`<estimator>/<metric>`, cases x dies). `manifest.json` records versions, the commit and the case
set's hash.

Plot one test case (needs matplotlib):

```bash
python docs/figures/plot_case.py mine.npz case.png
```

The figure at the top is this command on G84's case set, `gates/g84/dry/cases.npz`, a local build output that is not in
git.

## For coding agents

**Read first:** this file, then [PIPELINE.md](PIPELINE.md) (tools and status), the page in `docs/code/` for the folder
you are changing, and [gates/README.md](gates/README.md) with [gates/NUMBERS.md](gates/NUMBERS.md) for what has been
tested. Commands are those in steps 1 to 4, run from the repository root.

**Check that a step succeeded:**

| Step | Success |
|---|---|
| Install | The runaway example ends with `4.50x` for both numbers |
| Build a case set | Exit code 0 and the file exists; `CaseSet.load` validates shapes and splits |
| Score | Exit code 0, three files in `--out`; `field_model` or `bayes_power` has a lower peak error than `average` |
| Scorer unchanged | On G84's case set (where present), peak errors match [gates/g84/README.md](gates/g84/README.md): 6.27 / 5.15 K (`average`), 0.25 / 0.10 K (`field_model`), 2.29 / 0.45 K (`bayes_power`), top / bottom die |
| Code change | The tests of the module you touched pass; `python -m pytest tests/test_smoke.py` with `OTS_SMOKE=1` pins the end-to-end numbers (needs G71's run output) |

Write trial outputs outside `gates/`.

**Rules of this repository:**

- A gate is registered (`registration.md`, from [gates/registration_template.md](gates/registration_template.md))
  before its gated run: why, set-up, noise floor, pass bars, what would make it inconclusive, what a fail means.
- Never re-run until it passes. Changes to a registration are dated amendments with the reason, added below it.
- A run writes `runs/` (not in git) and a `manifest.json`; `python scripts/record_gate.py gNN` copies the verdict
  files to `record/`. Do not edit records.
- Registrations pin input files by SHA-256 (`python scripts/check_pins.py <registration.md>`). Files that gates pin,
  such as `bench/score.py`, `bench/metrics.py`, `thermal/response.py` and `power/maps.py`, stay byte-identical; new
  scoring code goes in `bench/report.py`, `bench/batch.py` or `thermal/native.py`
  ([docs/code/bench.md](docs/code/bench.md)).

## Repository

| Folder | What is in it |
|---|---|
| `opentsense/stack/` | Stack YAML (dies, layers, materials, bonds, cooling), a two-die stack generator, and converters to 3D-ICE, PACT and HotSpot |
| `opentsense/thermal/` | Thermal solves, the response-matrix operator, the leakage-temperature loop and its runaway boundary |
| `opentsense/power/` | VCD → OpenSTA per-instance power → per-tile maps; leakage(T) from ngspice; memory-die power from DRAM traffic |
| `opentsense/estimate/` | Estimators from a few sensors: Gaussian field model, sensor placement, Tikhonov power recovery, Kalman power over time, sensor models and fault check |
| `opentsense/bench/` | Benchmark: case-set format, estimators, metrics, one-command scoring (`opentsense-score`, `opentsense-batch`) |
| `configs/stacks/` | Stack YAML files |
| `gates/` | One folder per gate: registration, scripts, `README.md` with the verdict, `record/` with its result and manifest (`gates/NUMBERS.md` maps IDs) |
| `docker/` | Pinned tool environment (ORFS/OpenROAD, OpenSTA, Icarus, Verilator, 3D-ICE, PACT, HotSpot, ngspice) |
| `docs/code/` | One page per package folder: usage and formats |
| `scripts/` | Helper scripts |
| `tests/` | pytest tests |

### Designs the gates use

| Name in the gates | What it is | Source |
|---|---|---|
| Ibex | RV32 CPU core (lowRISC Ibex) | ORFS `asap7/ibex` and IHP |
| TPU | One 8 x 8 int8 weight-stationary systolic matrix tile (32-bit accumulators). Its header calls it "Google-TPU-style", but it is not a TPU chip: no buffers, memory interface or activation unit. Routed die 97 x 97 um on ASAP7 | ORFS `asap7/tpu`; RTL from LogikBench (Zero ASIC, MIT) at `62fc37ec` |

A millimetre-sized "TPU die" in a stack gate is a grid of this tile's power maps (G38: 10 x 10 tiles per mm), so it
has the tile's power texture, not an accelerator's floorplan.

### Large result files

Most result files over 1,000 lines are stored compressed: where a page names a file that is not there, look for `<file>.gz`.

## Licence

BSD 3-Clause (`LICENSE`), for OpenTSense's own code and data. Files from other projects keep their own licences:
`docker/models/7nm_*.pm` (ASAP7 device models, BSD 3-Clause, Arizona State University; notice in each file) and the
patches and build file in `docker/patches/` (each under the licence of the project it belongs to: PACT, HotSpot,
3D-ICE, SuperLU_MT). The tools and images the Docker builds use (pinned in `docker/versions.env`: 3D-ICE, HotSpot,
PACT, SuperLU_MT, OpenVAF, the ASAP7 and IHP kits, the ORFS image and an Ubuntu apt snapshot) are fetched at build
time under their own licences and are not part of this repository.
