"""F54 dry: every G109 CPU window's per-instance OpenSTA power (g81b/runs/g109-ibex-tt/<prog>/power/wNNN.txt) as
32 x 32 maps over the 76.726 um Ibex core (G99's layout, G100's instance locations), dynamic and leakage apart.

Per window it also records the report's total and the power of rows with no placed location (hierarchical blocks,
whose rows are subtotals of placed leaves: on aha-mont64 w000 the maps alone sum to the report's total), so the
maps' coverage is checked (`map_over_total`).

Usage (repo root): python gates/f54/dry/parse.py <out npz>
"""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from opentsense.power import maps  # noqa: E402

RUN = os.path.join(ROOT, "gates", "g81b", "runs", "g109-ibex-tt")
LOC = os.path.join(ROOT, "gates", "g100", "runs", "ibex-1400", "power", "ibex_loc.csv")
GRID = (32, 32)


def window(path, box, pos):
    inst, total = maps.read_power(path)
    dyn = maps.tile_map(inst, box, pos, GRID, col=0)[0] + maps.tile_map(inst, box, pos, GRID, col=1)[0]
    leak, _ = maps.tile_map(inst, box, pos, GRID, col=2)
    unplaced = sum(v[3] for n, v in inst.items() if n not in pos)
    return dyn, leak, total, unplaced


def main(out):
    box, pos = maps.read_locations(LOC)
    progs = sorted(os.path.basename(os.path.dirname(os.path.dirname(p)))
                   for p in glob.glob(os.path.join(RUN, "*", "power", "w000.txt")))
    keys, dyn, leak, total, unplaced = [], [], [], [], []
    for p in progs:
        for f in sorted(glob.glob(os.path.join(RUN, p, "power", "w*.txt"))):
            d, l, t, u = window(f, box, pos)
            keys.append(f"{p}/{os.path.basename(f)[:-4]}"); dyn.append(d); leak.append(l); total.append(t); unplaced.append(u)
        print(p, len(keys), flush=True)
    dyn, leak, total, unplaced = np.array(dyn), np.array(leak), np.array(total), np.array(unplaced)
    np.savez_compressed(out, keys=np.array(keys), dyn=dyn, leak=leak, total=total, unplaced=unplaced,
                        die_um=np.array(box))
    cover = (dyn.sum((1, 2)) + leak.sum((1, 2))) / total
    summary = {"windows": len(keys), "programs": progs, "map_over_total": [float(cover.min()), float(cover.max())],
               "unplaced_share": [float((unplaced / total).min()), float((unplaced / total).max())],
               "total_mW": [float(total.min() * 1e3), float(total.max() * 1e3)]}
    json.dump(summary, open(os.path.splitext(out)[0] + ".json", "w"), indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main(sys.argv[1])
