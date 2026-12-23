# OpenTSense

Open testbed for recovering per-die power and temperature in 2.5D/3D chip stacks from a few on-chip sensors.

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

Every tool, its inputs, outputs and status: `PIPELINE.md`.

## Designs the gates use

| Name in the gates | What it is | Source |
|---|---|---|
| Ibex | RV32 CPU core (lowRISC Ibex) | ORFS `asap7/ibex` and IHP |
| TPU | One 8 x 8 int8 weight-stationary systolic matrix tile (32-bit accumulators). Its header calls it "Google-TPU-style", but it is not a TPU chip: no buffers, memory interface or activation unit. Routed die 97 x 97 um on ASAP7 | ORFS `asap7/tpu`; RTL from LogikBench (Zero ASIC, MIT) at `62fc37ec` |

A millimetre-sized "TPU die" in a stack gate is a grid of this tile's power maps (G38: 10 x 10 tiles per mm), so it
has the tile's power texture, not an accelerator's floorplan.

## Large result files
Most result files over 1,000 lines are stored compressed: where a page names a file that is not there, look for `<file>.gz`.

## Quick start
Requires `pip >= 21.3` for editable `pyproject.toml` installs (`python -m pip install -U pip` on older venvs).
```
pip install -e .[dev]
pytest
opentsense-score CASES.npz --out results/   # score the estimators on one case set
```

## Licence
BSD 3-Clause (`LICENSE`), for OpenTSense's own code and data. Files from other projects keep their own licences:
`docker/models/7nm_*.pm` (ASAP7 device models, BSD 3-Clause, Arizona State University; notice in each file) and the
patches and build file in `docker/patches/` (each under the licence of the project it belongs to: PACT, HotSpot,
3D-ICE, SuperLU_MT). The tools and images the Docker builds use (pinned in `docker/versions.env`: 3D-ICE, HotSpot,
PACT, SuperLU_MT, OpenVAF, the ASAP7 and IHP kits, the ORFS image and an Ubuntu apt snapshot) are fetched at build
time under their own licences and are not part of this repository.
