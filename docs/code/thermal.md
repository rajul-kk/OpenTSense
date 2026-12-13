# `opentsense/thermal/` code notes

Moved from the docstrings on 24 Nov 2026; the code keeps a one-line summary of each.

## `opentsense/thermal/electrothermal.py`

### Module

Gate-level leakage-temperature loop on a linear thermal operator (G92).

Each instance carries its own leakage at a few temperatures (from per-temperature Liberty files). Its leakage at
its tile's temperature is interpolated log-linearly, extending the last segment beyond the table. Tile power is
dynamic power plus the summed instance leakage, and the steady loop is T = T_amb + R @ P(T).

### `segment`

Segment index k and weight w of each x on an ascending table t; outside it the end segments extend outwards
(w < 0 or > 1). The one log-linear rule of LeakModel and map_leakage.

### `perron`

Perron root of M >= 0 with no zero row, by power iteration from x = 1, as the Collatz–Wielandt bracket
lo <= rho <= hi (G101: closes to 1e-12 in 5 to 13 iterations, 110 to 240 times faster than eigvals at 1,024
tiles). Returns (lo, hi, x) with x the right Perron vector, or None if the bracket does not close.

### `rho`

Spectral radius of R @ diag(dP_leak/dT) at T, by central difference of each tile's own leakage. Power
iteration where its bracket is valid (M >= 0, no zero row) and closes; dense eigvals otherwise. Where the
difference stencil overflows (leakage at T + h, or the loop gain, beyond float range: T far past the table), the
loop gain is unbounded: inf. Non-finite T or R is an input error, not a runaway: ValueError.

### `map_leakage`

Per-cell leakage on die maps, for thermal.run.solve_kT's `leak`: each cell's power P_ref (W) at T_ref_K splits
into dynamic (1 - share) P_ref, fixed, and leakage share P_ref, which follows `curve` (relative leakage at
temps_C, log-linear between them and along the end segments beyond, as LeakModel) normalised to 1 at T_ref_K.
share: one value or {die: value}, each in [0, 1]. Returns (dynamic maps, leak) with leak(maps) -> {die: leakage
map (W)} at the maps' temperatures (K), and leak(None) -> the leakage at T_ref_K (share x P_ref).

## `opentsense/thermal/pact_capture.py`

### Module

Run PACT.py unchanged, but save the conductance matrix A and right-hand side b it hands to SuperLU.

PACT's SuperLU solver assembles A (one node per grid cell per layer, flattened as layer, row, col) and calls
scipy.sparse.linalg.splu once. Saving A lets the response operator reuse PACT's own model for many power
patterns with one factorisation (see thermal.response).
Usage (from $PACT_SRC): python pact_capture.py <out prefix> <PACT.py args...>

## `opentsense/thermal/native.py`

`solver(stack, A)` factorises an already captured PACT matrix (no PACT run) and returns a function from a list of
{die: (ny, nx) W} to (n, D, ny, nx) rises, solved in batches through `response._solves`. It is G84's `_make_solver`
in the package: on G71's seed-0 power it gives the same plumbing gap to G71's stored PACT fields as G109 recorded
(0.0050 K per die, 5 Dec). Kept out of `response.py`, which frozen gates pin by sha256.

## `opentsense/thermal/response.py`

### Module

Linear response operator of a stack, from PACT's own conductance matrix.

The steady model is linear: rise = G^-1 P. One PACT run (with capture) gives G; it is factorised once with the
same SuperLU options PACT uses, and each basis power pattern becomes one right-hand side.

### `build`

basis: list of {die: (ny, nx) W}. Returns R with R[k][die] = rise map (ny, nx) for basis pattern k,
as an array of shape (n_basis, n_dies, ny, nx) with dies in stack order.
observe (G93a, for large multi-die stacks): {die: (ny, nx) bool mask}. Then only those cells are kept, and R has
shape (n_basis, n_observed), cells ordered by die (in `observe` order) then row-major. dtype=np.float32 halves R.

### `_factor`

One captured PACT run on `power`: the factorised matrix, {die: PACT source layer}, and the system size.
Checks our right-hand side layout against PACT's, which must agree on every layer but the top (ambient term).

## `opentsense/thermal/run.py`

### Module

Run 3D-ICE, PACT and HotSpot on a stack and read back per-die temperature maps (K, shape (ny, nx), row i = y index i).

All three are expected inside the OpenTSense image: 3D-ICE-Emulator and hotspot on PATH, PACT in $PACT_SRC.

### `run_3dice`

Steady: {die: (ny, nx)}. With transient = (step_s, slot_s) and (n_slots, ny, nx) power: {die: (n_slots, ny,
nx)}, the map at the end of each slot (one Tmap per slot, appended; checked in the image, G94, 16 Nov).

### `_per_die`

{die: (n_dumps, ny, nx)} read back -> {die: (ny, nx)} steady or {die: (n_slots, ny, nx)}, after checking that
the solver wrote one map per slot.

### `run_pact`

capture=True also saves PACT's matrix and right-hand side as <workdir>/pact.A.npz and pact.b.npy.
transient = (step_s, slot_s) with (n_slots, ny, nx) maps: see pact_transient.

### `pact_transient`

{die: (n_slots, ny, nx)} at the end of each slot, on PACT's own network: its conductance matrix A (captured
from one steady PACT run) and its node capacities C (cv x cell volume, as Solid.py), integrated by backward Euler,
C (T_k+1 - T_k) / step + A T_k+1 = P, from ambient. PACT's own transient path calls Xyce, which the image lacks,
and its power PWL delays every slot by one slot (G94 draft, 16 Nov).

### `read_hotspot`

HotSpot's grid steady or transient dump, as lines: per dump ("t = ..." opens each one in a transient dump),
"Layer n:" then one "index temperature" line per cell, row 0 at the top edge (temperature_grid.c set_bgmap), so
rows are flipped to ours. Returns {layer index: (n_dumps, ny, nx)}.

### `solve_kT`

Steady maps with temperature-dependent conductivity (materials with k_T_exp) and, if `leak` is given,
temperature-dependent power, for any of the three runners. The solvers are linear, so this is a fixed-point
loop: each layer gets its own copy of every such material at the layer's temperature (a die: the mean over its
T-dependent cells; a passive layer: the mean of its nearest die or dies), and each die's power is `power` plus
leak(maps) at the previous solve's maps (electrothermal.map_leakage; the first solve at leak(None), the
leakage at its reference temperature), until no map moves by more than tol_K. One k per layer, not per cell: a
hotspot's own lower k is not modelled. A leakage loop that runs away raises Runaway as soon as a map passes
RUNAWAY_RISE_K above ambient; one that is still moving after max_it solves raises RuntimeError.
Returns (maps, iterations).

## `opentsense/thermal/runaway.py`

### Module

Runaway boundary of the leakage-temperature loop (goal U4): Newton with a spectral-radius test, and every runaway
verdict confirmed by fixed-point iteration.

The steady loop is F(T) = T - T_amb - R (P_dyn + P_leak(T)) = 0 on the tile operator R (`electrothermal`). Following
Thermo's report 9.37 (Newton-PCG on the full field with Jacobian A - E D W, and a spectral-radius stability test along
the monotone iteration; 150 of 150 cases classified there), this uses Newton steps with the Jacobian
J = I - R diag(dP_leak/dT), solved densely since R is a tile operator, and checks rho = spectral radius of
R diag(dP_leak/dT) at every iterate:
- the step falling under `tol` with rho < 1: converged (a stable fixed point, whatever the table);
- rho reaching 1, a step that is not finite or lands where the leakage overflows (`rho` returns inf; c6 v2), or a
  fixed point with rho >= 1: Newton's runaway, which then has to be confirmed (below);
- neither within `max_it`: not converged (reported separately, unlike G74's inner solve).

Newton's runaway exits rely on its iterates staying below the lowest fixed point, which holds only for leakage convex
in T. The log-linear tables are exponential within each segment but not convex across a knot where the log slope
falls, and Liberty-derived tables mostly are not (G92e's: most instances; c6's SVT). There a step can overshoot a
stable fixed point into rho >= 1 with `monotone` still True (C6-3: one tile, R = 30 K/W, a stable root at 319.80 K
with rho 0.952; Newton steps to 320.91 K, rho 1.006). So a runaway verdict stands only once `lowest_fixed_point`,
which needs R >= 0, dyn >= 0 and leakage increasing in T but no convexity, passes `T_cap` too. Every verdict
is relative to T_cap (default 1000 K): "runaway" means no operating point at or below it.

Limit: the certificates compare floating-point evaluations of the loop map H, with a margin for the rounding of the
matrix product only (not of the per-tile leakage sum or the interpolation). A boundary within about 1e-10 K of a
probe's H(U) - U, or a root within that of T_cap, can be classified on the wrong side (found in testing: built with
thousands of summed instances or a cap set to 2^-36 K; endpoints off by ~1e-13 relative). That is about nine orders
below critical_scale's rtol (1e-4), so brackets hold to their tolerance; exact enclosures would need interval
arithmetic on every evaluation.

### `operator`

R as the loop uses it: >= 0. R = A^-1 B of a conduction matrix is >= 0 exactly; solves can leave round-off
negatives (down to 1e-12 of the largest entry), which are set to 0 here once, so every verdict refers to that
projected operator. Larger negatives are refused: the monotone arguments below need R >= 0.

### `upper_solution`

True if a point U >= T at or below T_cap has H(U) <= U in every tile, H(U) = T_amb + R (dyn + P_leak(U)), with a
margin for the rounding of H. H is monotone and H(T_amb) >= T_amb, so H then maps [T_amb, U] into itself and a
fixed point exists there (Tarski); a small final step alone does not show that (it also happens just past the
fold). U = T + d x, x the Perron vector of R diag(dP/dT) at T (ones where it has none), d from 1e-6 to 1 K.

### `lowest_fixed_point`

Fixed-point iteration T <- T_amb + R (dyn + P_leak(T)) from T_amb. With R >= 0 (`operator`), dyn >= 0 and
leakage increasing in T, T_amb is below every fixed point and the iterates rise monotonically without passing the
lowest one; convexity is not needed. Returns (status, T, iterations):
- "converged": a step under tol and an upper solution at or below T_cap (`upper_solution`): a fixed point exists
  at or below T_cap, and T approximates the lowest one, where the loop settles from T_amb (no rho test: a
  finite-difference rho there misreads a point just below the fold as rho >= 1);
- "runaway": a finite iterate above T_cap, K (a lower bound of every fixed point: none at or below T_cap);
- "not_converged": max_it reached (near the boundary the iteration slows like 1 / (1 - rho)), a small step with
  no upper solution found (just past the fold, or too close to it to tell), or an iterate that overflowed before
  passing T_cap (it bounds nothing).

### `classify.by_fixed_point`

Newton gave no certified operating point: the fixed-point iteration decides. Its rho is reported only
(`electrothermal.rho` itself, not the `_rho` G101 swaps in to record Newton's).

### `critical_scale_1tile`

Analytic boundary for one tile with leakage c exp(a (T - 273.15)), T in K: a fixed point exists while
c <= exp(-a (T_c - 273.15)) / (r a), with T_c = T_amb + r dyn + 1/a (where the loop's line touches the leakage
curve). Returns that largest c.

### `critical_scale`

Largest leakage scale s with an operating point (a stable fixed point, or the lowest fixed point the loop
reaches from T_amb when Newton's runaway had to be checked) at or below T_cap (classify's, 1000 K unless passed
in kw), by bisection in log s on `classify`'s status.
make_leak(s) -> LeakModel with every instance's leakage times s. Needs classify(lo) converged and classify(hi)
runaway. Returns (s_lo, s_hi, n_classified): s_lo converged, s_hi runaway, s_hi / s_lo - 1 <= rtol.
Raises RuntimeError if the bracket is wrong or any probe is not converged (the boundary is then not located).

## `opentsense/thermal/network.py`

Own sparse steady thermal network of a stack, laid out like PACT's resistor network (one node per plane, row and
column, with the sink film last, plus an interface node on each lateral edge that joins two materials), so each edge
is one material. `Network(stack).matrix()` is the conductance matrix; `tile_operator(net, dies, window)` solves it
for 1 W in each tile, giving the tile operator R in our row order (y from the low edge; die-major, row-major
over the window).
Stacks with more than one sink are refused. Gate F78 compares it with PACT's captured operators (pending).

## `opentsense/thermal/pdn.py`

Supply network coupled into the certified runaway margin. Each tile has a temperature T and a cell-supply deficit
d (VDD drop plus VSS rise). `transfer` gives one net's tile transfer resistance A from its resistor edges and
sources. `Coupled` is the map from (T, d) to the next (T, d) on a two-tier tile operator R. Dynamic current grows as
the voltage drops; leakage grows with T and, through kappa (DIBL), with the deficit; and A scales with the Cu TCR
at each tier's hottest tile. `safe` certifies an invariant box below T_cap and above V_floor; `runaway` certifies
that no admissible fixed point exists (leakage evaluated at V_floor). `critical_scale` bisects in log s between the
two and returns (s_lo, s_top, s_hi). With A = 0 and kappa = 0 it reproduces the one-tile analytic margin
(`tests/test_pdn.py`).
