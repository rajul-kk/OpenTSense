"""Native-scale tiling: a grid of real-size cores, each at its own window's power, placed on a die map (F54)."""
import numpy as np


def core_maps(keys, dyn, leak, clock_scale, arm="instance"):
    """{program: (n_windows, fy, fx) W} per core; dynamic power x clock_scale; `uniform` spreads each window evenly.

    keys: "<program>/<window>" per row of dyn and leak (n, fy, fx), as F54's parse.py writes them.
    """
    m = np.asarray(dyn) * clock_scale + np.asarray(leak)
    if arm == "uniform":
        m = np.broadcast_to(m.sum((1, 2))[:, None, None] / m[0].size, m.shape)
    out = {}
    for k, w in zip(keys, m):
        out.setdefault(str(k).split("/")[0], []).append(w)
    return {p: np.array(v) for p, v in out.items()}


def place_cores(progs, maps, segs, n_core, pitch_um, cell_um, origin, shape, idle_share, seed, idle="idle"):
    """(len(progs) * segs, ny, nx) W: an n_core x n_core grid of cores from `origin` (row, col cell), one map per case.

    In case (program p, segment s) core k runs p's window floor(s W / segs) + o_k (mod W), with seeded offsets o_k;
    a seeded share of cores runs the `idle` program instead. Each core's fy x fx map is deposited at real coordinates.
    """
    rng = np.random.default_rng(seed)
    k = n_core * n_core
    off = rng.integers(0, 10 ** 6, k)          # draw order (offsets, then idle) is F54's; changing it changes every map
    is_idle = rng.random(k) < idle_share
    fy, fx = next(iter(maps.values())).shape[1:]
    ty, tx = ((np.arange(f) + 0.5) * pitch_um / f for f in (fy, fx))   # fine-tile centres within a core, um
    r0, c0 = origin
    out = []
    for p in progs:
        for s in range(segs):
            M = np.zeros(shape)
            for j in range(k):
                w = maps[idle if is_idle[j] else p]
                m = w[(s * len(w) // segs + off[j]) % len(w)]
                cy, cx = divmod(j, n_core)
                rows = r0 + ((cy * pitch_um + ty) // cell_um).astype(int)
                cols = c0 + ((cx * pitch_um + tx) // cell_um).astype(int)
                np.add.at(M, (rows[:, None], cols[None, :]), m)
            out.append(M)
    return np.array(out)


def set_totals(inst, totals):
    """Report lines with each named instance's total power replaced (SRAM macros at CACTI power, as F55).

    totals: {name: W}; names may drop the report's escape backslashes. Returns (new lines, report names replaced).
    """
    names = {n.replace("\\", ""): n for n in inst}
    out = dict(inst)
    for m, w in totals.items():
        out[names[m]] = (0.0, 0.0, 0.0, float(w))
    return out, [names[m] for m in totals]
