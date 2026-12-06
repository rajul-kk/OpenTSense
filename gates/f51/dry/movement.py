"""F51 part (b) dry measurement: how far realistic sources move the per-die peak (draft.md, "Part (b) dry design").

Train and cal cases only (test rows are dropped at load; checks.py compares the kept programs with each build's
record). Order-free: every statistic is over ordered pairs of steady-state cases. Per pair (i, j) on one die: peak
displacement in mm, spatial cooling max T_j - T_j[argmax T_i], raw drop T_i[a_i] - T_j[a_i], and whether the
stack-wide hottest die changes. Aggregation: median and 90th percentile over each active (non-idle) program's
pairs, then the mean over programs.
Computes no estimator score.
Usage (from opentsense/): python gates/f51/dry/movement.py <out.json> [--hotspot]
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense.bench.cases import CaseSet

SETS = {"g71": "gates/g109/runs/gated/g71.npz", "s2": "gates/g109/runs/gated/s2.npz",
        "s2_real": "gates/f49/runs/gated/s2_real.npz"}
HOTSPOT_SEED = 5101          # fresh; F46's scored set used 4603
REGION_UM = {"g71": 250.0, "s2": 2750.0, "s2_real": 2750.0}   # CPU 4 x 4 toggle-share regions (draft)
CLASSES = ("within", "switch", "to_idle", "from_idle")


def load_traincal(path):
    """T (N, D, ny, nx), group, dies, cell_um of the train+cal cases only. CaseSet's validation rejects any split
    outside train/cal/test; checks.py compares the kept programs with each build's programs_by_split."""
    cs = CaseSet.load(str(path))
    keep = cs.split != "test"
    T, group = cs.T[keep], cs.group[keep]
    return {"T": T, "group": group, "dies": [str(d) for d in cs.dies], "cell_um": float(cs.cell_um)}


def pair_stats(T, i, j, cell_um):
    """Per ordered pair on one die: displacement (mm), spatial cooling and raw drop (K). T is (N, ny, nx)."""
    N, ny, nx = T.shape
    flat = T.reshape(N, -1)
    a = flat.argmax(1)
    r, c = np.divmod(a, nx)
    disp = np.hypot(r[i] - r[j], c[i] - c[j]) * cell_um / 1000.0
    old_site_j = flat[j, a[i]]
    return {"disp_mm": disp, "cool_spatial_K": flat[j, a[j]] - old_site_j, "drop_raw_K": flat[i, a[i]] - old_site_j}


def pairs(group, kind):
    """Ordered pair indices (i, j) for a pair class. Idle (asleep segments at 0 W) is kept out of `within` and
    `switch`; its two directions are separate classes because the statistics are asymmetric in (i, j)."""
    g = np.asarray(group)
    same = g[:, None] == g[None, :]
    idle = g == "idle"
    ii, jj = np.meshgrid(np.arange(len(g)), np.arange(len(g)), indexing="ij")
    if kind == "within":
        m = same & ~np.eye(len(g), dtype=bool) & ~idle[:, None]
    elif kind == "switch":
        m = ~same & ~idle[:, None] & ~idle[None, :]
    elif kind == "to_idle":
        m = ~idle[:, None] & idle[None, :]
    elif kind == "from_idle":
        m = idle[:, None] & ~idle[None, :]
    else:
        raise ValueError(kind)
    return ii[m], jj[m]


def active_program(group, i, j, kind):
    """The non-idle program of each pair, the aggregation unit (from_idle pairs all start in idle)."""
    return np.asarray(group)[j if kind == "from_idle" else i]


def aggregate(values, start_group):
    """Median and 90th percentile per program, then the mean over programs (protocol section 4)."""
    gs = sorted(set(start_group.tolist()))
    med = [np.median(values[start_group == p]) for p in gs]
    p90 = [np.percentile(values[start_group == p], 90) for p in gs]
    return {"median": float(np.mean(med)), "p90": float(np.mean(p90)), "programs": len(gs), "pairs": int(len(values))}


def hottest_die(T):
    """Index of the stack-wide hottest die per case; T is (N, D, ny, nx)."""
    return T.reshape(len(T), T.shape[1], -1).max(2).argmax(1)


def die_hops(T, i, j):
    hot = hottest_die(T)
    return float((hot[i] != hot[j]).mean())


def measure(data, die, kind):
    T = data["T"][:, data["dies"].index(die)]
    i, j = pairs(data["group"], kind)
    st = pair_stats(T, i, j, data["cell_um"])
    prog = active_program(data["group"], i, j, kind)
    out = {k: aggregate(v, prog) for k, v in st.items()}
    out["die_hop_share"] = die_hops(data["T"], i, j)
    return out


def hotspot_comparator():
    """F46's hotspot generator on g71 with a fresh seed: 8 zones x 20 cases, solved on g71's operator."""
    from gates.f46 import build_cases as bc
    ctx = bc.g71_context(lambda p: p)
    rng = np.random.default_rng(HOTSPOT_SEED)
    powers, P_bins, meta = bc.hotspot_powers(ctx, rng)
    cs = bc.case_set(ctx, powers, P_bins, meta, rng, "train", "seen-group")
    return {"T": cs.T, "group": cs.group, "dies": [str(d) for d in cs.dies], "cell_um": float(cs.cell_um)}


def resolution(name, die, cell_um):
    """Cell pitch, and the CPU toggle-share region pitch on the CPU die only (DRAM dies use bank layouts)."""
    return {"cell_um": cell_um, "region_um": REGION_UM.get(name) if die in ("bot", "base") else None}


def main(out, with_hotspot):
    t0 = time.perf_counter()
    data = {n: load_traincal(ROOT / p) for n, p in SETS.items()}
    res = {"seed_hotspot": HOTSPOT_SEED if with_hotspot else None, "sets": SETS, "rows": []}

    def row(name, die, kind, d):
        res["rows"].append({"set": name, "die": die, "class": kind, **resolution(name, die, d["cell_um"]),
                            **measure(d, die, kind)})

    for name in SETS:
        for die in (["bot"] if name == "g71" else ["base"] + [f"d{k}" for k in range(8)]):
            for kind in CLASSES:
                row(name, die, kind, data[name])
    if with_hotspot:
        hs = hotspot_comparator()
        for kind in ("within", "switch"):
            row("hotspot_g71", "bot", kind, hs)
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)   # Windows peak working set, as F50b
    res["peak_rss_GB"] = None if peak is None else round(peak / 2**30, 3)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("ok", len(res["rows"]), "rows", res["wall_s"], "s")


if __name__ == "__main__":
    main(sys.argv[1], "--hotspot" in sys.argv[2:])
