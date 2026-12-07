"""F55 dry: cva6 32x32 tile maps as G109 builds them (G75 report, inst_loc.csv, pmaps.tile_map), with the 8 fakeram
lines replaced by CACTI power (dry/out/power.json), per cell type and scale. Reports, per window and arm: total, macro
share, peak tile and whether it holds a macro, and the shape change at fixed total (G109 rescales the CPU block to a
fixed power, so only the normalised map reaches its cases). Usage (repo root): python gates/f55/dry/maps.py
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
from opentsense.power import maps as pmaps  # noqa: E402

LOC = os.path.join(ROOT, "..", "..", "_build", "g52", "asap7-cva6", "inst_loc.csv")
G75 = os.path.join(ROOT, "gates", "g75", "runs", "main", "power", "cva6_{}.txt")
ARMS = [("itrs-hp", 1.0), ("itrs-hp", 0.5), ("itrs-hp", 0.25), ("itrs-lstp", 1.0), ("itrs-lop", 1.0)]
GRID = (32, 32)


def arm_tag(arm):
    return "g75" if arm is None else f"{arm[0]}x{arm[1]}"


def replace_macros(inst, pw_k, arm):
    """G75's report lines with each macro's total set to CACTI power x scale (arm None: unchanged)."""
    names = {n.replace("\\", ""): n for n in inst}
    cur = dict(inst)
    if arm is not None:
        cell, s = arm
        for m, r in pw_k.items():
            cur[names[m]] = (0.0, 0.0, 0.0, r[cell]["total_W"] * s)
    return cur, [names[m] for m in pw_k]


def main():
    box, pos = pmaps.read_locations(LOC)
    pw = json.load(open(os.path.join(HERE, "out", "power.json")))["windows"]
    res = {}
    print("win arm            total_mW macro% peak_uW peak_is_macro  L1(shape vs G75)  corr")
    for k in ("k0", "k1", "k2", "k3", "k4"):
        inst, _ = pmaps.read_power(G75.format(k))
        _, macros = replace_macros(inst, pw[k], None)
        macro_tiles = {pmaps.tile_index(pos[m], box, GRID) for m in macros}
        base, miss = pmaps.tile_map(inst, box, pos, GRID)
        assert all(m in pos for m in macros), k
        print(f"{k}: {miss} report lines without a location (as in G109)")
        rows = {}
        for arm in [None] + ARMS:
            cur, _ = replace_macros(inst, pw[k], arm)
            M, _ = pmaps.tile_map(cur, box, pos, GRID)
            macro = sum(cur[m][3] for m in macros)
            pk = np.unravel_index(M.argmax(), M.shape)
            a, b = M / M.sum(), base / base.sum()
            row = {"total_W": float(M.sum()), "macro_share": macro / float(M.sum()), "peak_W": float(M.max()),
                   "peak_tile": [int(pk[0]), int(pk[1])], "peak_is_macro": tuple(pk) in macro_tiles,
                   "L1_shape_vs_g75": float(np.abs(a - b).sum()), "corr_vs_g75": float(np.corrcoef(a.ravel(), b.ravel())[0, 1])}
            tag = arm_tag(arm)
            rows[tag] = row
            print(f"{k}  {tag:14s} {row['total_W'] * 1e3:8.2f} {100 * row['macro_share']:5.1f} {row['peak_W'] * 1e6:8.1f}"
                  f"  {str(row['peak_is_macro']):5s}  {row['L1_shape_vs_g75']:.3f}  {row['corr_vs_g75']:.3f}")
        res[k] = rows
    json.dump(res, open(os.path.join(HERE, "out", "maps.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
