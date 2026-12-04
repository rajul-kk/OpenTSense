"""F52 dry, step 1 summary: TT control vs G109's power files, SS/TT and FF/TT ratios per OpenSTA group and 4 x 4 region.

Usage: python gates/f52/dry/summarise.py <power dir> <out.json>
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense.power import maps

RUN = ROOT / "gates/g81b/runs/g109-ibex-tt"
LOC = ROOT / "gates/g100/runs/ibex-1400/power/ibex_loc.csv"
NUM = r"[-+]?\d+\.\d+e[-+]\d+"
GROUPS = ("Sequential", "Combinational", "Clock", "Total")


def groups(path):
    txt = path.read_text(errors="replace")
    out = {}
    for g in GROUPS:
        m = re.search(rf"^{g}\s+({NUM})\s+({NUM})\s+({NUM})\s+({NUM})", txt, re.MULTILINE)
        out[g] = [float(m.group(i)) for i in range(1, 5)]
    return out


def region_map(path, box, pos):
    inst, _ = maps.read_power(path)
    placed = {i: v for i, v in inst.items() if i in pos}
    M, _ = maps.tile_map(placed, box, pos, (4, 4), col=3)
    return M.ravel()


def main(pdir, out):
    pdir = Path(pdir)
    box, pos = maps.read_locations(LOC)
    res = {"windows": {}}
    for tt in sorted(pdir.glob("*_TT.txt")):
        p, w = tt.stem.rsplit("_", 2)[:2]
        ref = RUN / p / "power" / f"{w}.txt"
        g = {c: groups(pdir / f"{p}_{w}_{c}.txt") for c in ("TT", "SS", "FF")}
        m = {c: region_map(pdir / f"{p}_{w}_{c}.txt", box, pos) for c in ("TT", "SS", "FF")}
        _, ref_total = maps.read_power(ref)
        ref_map = region_map(ref, box, pos)
        row = {"tt_total_W": g["TT"]["Total"][3], "g109_total_W": ref_total,
               "tt_control_rel_diff": abs(g["TT"]["Total"][3] - ref_total) / ref_total,
               "tt_map_max_rel_diff": float(np.max(np.abs(m["TT"] - ref_map) / ref_map))}
        for c in ("SS", "FF"):
            row[c] = {"group_total_ratio": {k: g[c][k][3] / g["TT"][k][3] for k in GROUPS},
                      "leakage_ratio": g[c]["Total"][2] / g["TT"]["Total"][2],
                      "region_ratio_min": float((m[c] / m["TT"]).min()),
                      "region_ratio_max": float((m[c] / m["TT"]).max()),
                      "region_ratio_spread": float((m[c] / m["TT"]).max() / (m[c] / m["TT"]).min() - 1),
                      "share_cosine_to_tt": float(m[c] @ m["TT"] / np.linalg.norm(m[c]) / np.linalg.norm(m["TT"]))}
        res["windows"][f"{p}/{w}"] = row
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
