# `opentsense/stack/` code notes

Moved from the docstrings on 24 Nov 2026; the code keeps a one-line summary of each.

## `opentsense/stack/floorplan.py`

### Module

Block floorplans for millimetre-scale dies (G93): rectangles from published die layouts, one power density each.

This is the way HotSpot's own ev6.flp was made (blocks read off a die photo). A floorplan YAML:

    name: zen3_ccd
    size_um: [w, h]
    total_W: 85                    # optional: scale every block's density by one factor so the die sums to this
    background_W_mm2: 0.05         # area no block covers (periphery, fill)
    sources: {isscc22: "AMD, ISSCC 2022 2.7 ...", ...}
    blocks:
      - {name: core0, rect_um: [x, y, w, h], W_mm2: 2.0, kind: logic, source: isscc22, grade: assumption}

`grade` says where each block's position and size come from: primary (the designer's own paper or slides),
secondary (press or teardown reports), assumption (stated here, to sweep). Densities are per block and uniform:
at G93's cells (0.25 to 0.5 mm) the 97 um texture of a routed tile averages out inside one cell, so only the block
layout and its densities reach the solver. `density_from_maps` gives a routed tile's mean density, so a block can
take its density from our own real-activity runs. `power_map` rasterises by exact area overlap, so totals are kept.

## `opentsense/stack/gen.py`

    python -m opentsense.stack.gen OUT.yaml [--name] [--size-um] [--grid] [--htc] [--top-um] [--bot-um] [--bond-um] [--bond-k] [--k-T-exp]

Writes a face-to-face two-die stack (copper spreader, TIM, `top` die, bond, buried `bot` die). The defaults load to
the same model as `configs/stacks/g71_3d.yaml` (tested). The fresh tier's stack (F74 draft) is
`--top-um 100 --bot-um 50 --bond-um 10`: G71's materials and footprint with a new geometry, since G109 D7 already
swapped the dies' roles on G71's.

## `opentsense/stack/model.py`

### Module

Stack description: one YAML file per stack.

Layers are listed from the heat sink downwards (top first), matching 3D-ICE's stack order.
Units in the YAML are SI except lengths, which are in micrometres. Example:

    name: single_die
    size_um: [1000, 1000]
    grid: [32, 32]
    ambient_K: 300
    heat_sink: {htc: 5.0e4}          # W/(m^2 K); side: top (default) or bottom
    materials:
      silicon: {k: 130, cv: 1.63566e6}   # W/(m K), J/(m^3 K)
    layers:
      - {name: spreader, material: copper, thickness_um: 500}
      - {name: tim, material: tim, thickness_um: 25}
      - {name: die0, die: true, material: silicon, thickness_um: 50, source_um: 2}

Optional per layer:
- n_sub: split the layer, or a die's bulk, into n_sub equal sublayers; every solver uses one node per sublayer, so
  thick layers need splitting for hotspots to converge.
- source_side (dies): bottom (the default) or top.
- regions: lateral material map. The layer's `material` fills the layer (for a chiplet layer, the gap: underfill or
  mould); each region {material, rect_um: [x, y, w, h]} overrides it inside its rectangle, through the whole layer
  (for a die: bulk and source). Rectangles must lie on the cell grid and must not overlap. x runs along size_um[0]
  (grid columns), y along size_um[1] (grid rows), from the lower-left corner.

Optional per material (package-level realism, 16 Nov):
- k_lateral: in-plane conductivity when it differs from k, which is then the vertical one (bump, TSV and bond layers;
  `bond_material` computes both). Only 3D-ICE models the difference; HotSpot and PACT are isotropic and use k.
- k_T_exp: k (and k_lateral) scale as (T / 300 K)^-k_T_exp; k is the 300 K value. Silicon is about 1.3. Solvers are
  linear, so `thermal.run.solve_kT` iterates on each layer's temperature.

Optional heat_sink key opposite_htc: a second convective boundary on the face away from the sink (the path down
through package and board), W/(m^2 K). Only 3D-ICE has it; HotSpot and PACT refuse such a stack.

Optional `coldplate` (a ColdPlate, set in code, goal 19): a liquid cold plate of straight microchannels on the sink
face in place of the uniform coefficient (htc is then unused). The coolant enters at ambient_K and warms along the
channels, so the field tilts from inlet to outlet. Only 3D-ICE models channels (its 2-resistor model, 2RM);
HotSpot and PACT refuse such a stack.

Power maps are (ny, nx) arrays over the whole stack footprint, one per die layer. `place` puts a die-local map into
a rectangle of the footprint.

### `bond_material`

Effective material of a layer of parallel metal columns (bumps, TSVs, hybrid-bond pads) at area `fraction` in
a fill: vertical k by the parallel rule, in-plane k by Maxwell-Garnett for aligned cylinders, cv by volume.

### `Stack.place`

A die-local power map P (rows = y from the rectangle's lower edge) -> (ny, nx) map over the footprint.
P's shape must equal the rectangle's cell count.

### `Stack.sublayers`

(layer, kind, thickness um) for every solver sublayer, starting at the side away from the heat sink.
kind is "src" for a die's source layer, "bulk" for its bulk sublayers and "" for a passive layer.

## `opentsense/stack/to_3dice.py`

### Module

Stack -> 3D-ICE 4.0 input (.stk, one .flp per die, one .lyt per layer with regions).

3D-ICE works in micrometres, so k is in W/(um K) and cv in J/(um^3 K). Power maps are (ny, nx) arrays in W,
row i = y index i from the die's lower edge. Each grid cell becomes one floorplan element.
Stack element names get an S_ prefix because some words (e.g. spreader) are 3D-ICE keywords.
A material with k_lateral is written with three conductivities, and opposite_htc becomes a second heat sink on the
other face (3D-ICE 4.0 grammar: `topsink bottomsink`); neither HotSpot nor PACT has them. A cold plate becomes a
`microchannel 2rm` definition and a channel element under a cover layer on top of the stack, with no heat sink
(the coolant takes the heat; 3D-ICE refuses a channel as the top-most element; units um, ml/min and W/(um^2 K) as in
its mc2rm tests).
A layer with regions gets a layout file: the layer's material is the base, and each rectangle of a layout overrides
it (3D-ICE 4.0 `layout`, cells not covered keep the base material). A die with regions uses pre-declared layer types
for its bulk and source, because only a declared layer can carry a layout.
Transient (G94): power maps are (n_slots, ny, nx); each element gets one power value per slot, the solver runs
`transient step S, slot T`, and each die's Tmap is written at the end of every slot (`read_tmaps` splits the file).

### `steps_per_slot`

Steps per slot as 3D-ICE's parser computes it from the values we write (%.6e): both are multiplied by 10
until whole, then divided as uint32 (stack_description_parser.y, types.h). Checked in the image (G94 probe,
16 Nov): step 3e-4, slot 1.5e-3 needs 10^20 as floats, overflows uint32, and runs with a wrong slot length and no
error. So refuse any pair that is not exact in that arithmetic.

### `write`

power: {die layer name: (ny, nx) array in W}, or (n_slots, ny, nx) with transient = (step_s, slot_s).
Returns the .stk path; maps go to tmap_<die>.txt (the final map, or one per slot).

## `opentsense/stack/to_hotspot.py`

### Module

Stack -> HotSpot 7 grid-model input (config, layer configuration file, one floorplan per layer, power trace).

HotSpot's layer file (.lcf) lists layers from the one farthest from the sink (layer 0) to the one next to it, and
HotSpot always adds two package layers after the last one: a heat spreader and a heat sink, square, of side
s_spreader / s_sink. The sink cells connect to ambient through r_convec * s_sink^2 / (cell area), i.e. a per-cell
heat transfer coefficient h = 1 / (r_convec * s_sink^2). To match 3D-ICE's and PACT's per-cell HTC on the sink face,
both package layers are made 1 nm thick (copper): their vertical resistance and lateral conductance are then
negligible against any real layer (to be confirmed in the G93a dry run).
The sink's convection share is counted 1.5 times by HotSpot's detailed-3D model: the sink cell's rz includes
r_convec * s_sink^2 / (cell area) (populate_R_model_grid), the sink-to-ambient branch uses that rz in full
(build_transient_grid_matrix: "all nodes are connected to the ambient", R = rz), and the spreader-to-sink branch
uses rz_spreader/2 + rz_sink/2 (find_res, detailed_3D branch). So r_convec = (2/3) / (htc * s_sink^2) gives a total
cell-to-ambient resistance of 1 / (htc * cell area), as in 3D-ICE and PACT (checked on a small stack, G93a).
Both package layers must be at least as large as the chip, and strictly larger: HotSpot builds peripheral package nodes
from (side - chip size), and an exactly chip-sized spreader makes the system singular (SuperLU then leaves the power
vector in place, and the grid dump prints power, not temperature). The side is 1.001 x the chip's longer side; with
1 nm layers the result moved by < 1e-3 K between 1.0001x and 1.1x (G93a dry run).

Every layer's floorplan covers our grid with rectangles of whole cells, one unit per rectangle of equal material (and,
on a source layer, equal power per cell in every slot); HotSpot's grid (grid_rows x grid_cols) is our grid, so with
grid_map_mode avg each cell gets exactly its own material and power, as with one unit per cell. Per-cell units hit
HotSpot's limits on large stacks: MAX_UNITS = 8192 per floorplan and trace, and an n_units^2 wire-density matrix per
floorplan (flp.c), about 620 MB per layer at 8800 cells (G93 S3). Block floorplans and regions need a few dozen.
With regions, each unit carries its own volumetric heat capacity and resistivity, which needs -detailed_3D on (used
always, for one code path). Dies: bulk sublayers carry no power, the source layer does.
The power trace is one line of names and one line of values per slot over every source unit; the image's HotSpot
reads lines of up to LINE_SIZE - 1 characters (raised to 1048576 by the image patch, G93a amendment 1; stock: 65536).

Transient (G94): power maps are (n_slots, ny, nx), one trace row per slot, sampling_intvl = the slot. Built with
SuperLU (as the image is), HotSpot advances each interval by ONE backward-Euler step of the whole interval (its
adaptive loop is commented out: RCutil.c backward_euler, temperature_grid.c compute_temp_grid), so its time step is
the slot, and the step of transient = (step, slot) is not used: refine by splitting slots into rows. It starts from
init_temp (ambient here; HotSpot's default is 333.15 K) and dumps the grid after each row (-grid_transient_file,
6 decimals with the image patch's amendment 2).
HotSpot multiplies every capacitance by C_FACTOR = 0.333, "fitting factor to match floworks (due to lumping)"
(temperature.h, RCutil.c getcap), so cv is written divided by it: the network then holds the physical heat capacity,
as in 3D-ICE and PACT. Without it HotSpot heated about 3x too fast (G94 probe, 16 Nov: 7.77 against 5.60 K at 12 ms on
a small stack; 5.58 K with it). Steady results do not depend on cv.

### `write`

power: {die layer name: (ny, nx) array in W}, or (n_slots, ny, nx) with transient = (step_s, slot_s).
Returns (paths dict, {die: HotSpot layer index of its source}).

## `opentsense/stack/to_pact.py`

### Module

Stack -> PACT input (layer CSV, stack config, model config, per-layer floorplan and ptrace CSVs).

PACT attaches its heat sink after the LAST layer it is given. With the sink on top that is the reverse of our
top-first order; with the sink at the bottom it is our order. PACT (as released) only accepts a fixed set of
material labels, so our materials are mapped onto them, the label's properties coming from our material. Beyond
those labels a material keeps its own name, which needs the image's PACT patch (pact-labels.patch: any label with a
section in the stack config is an isotropic solid). Each die becomes a bulk layer plus a source layer. Layers with
regions get one label per grid cell.
PACT numbers its grid rows from the opposite edge to ours; `rows` and `cell` are the only places that know it.

### `rows`

A (..., ny, nx) map in our row order <-> PACT's: PACT row r is our row ny-1-r (the map is its own inverse;
point-source check in exploratory gate G47).

### `rhs`

Power pattern {die: (ny, nx) W} as a right-hand side in PACT's (layer, row, col) node order, up to the last
source layer (PACT's own b adds the ambient term on the layer next to the sink).

### `capacity`

Heat capacity of every PACT node (J/K) in PACT's order, as PACT's Solid.py sets it: cv x cell volume; the
sink film is PACT's last node layer.
