"""F74 fresh tier, stage 2 (draft "`fresh-all` recipe"): native-scale Ibex and TPU tiles on f74_fresh, G109's train
programs plus the 8 new ones, read by one fresh chip per G102 profile -> <out>/fresh-all_<profile>.npz and
<out>/build_all.json. Test temperatures go to the .npz only; nothing is scored or printed.
Usage (from opentsense/): python gates/f74/build_all.py <out dir>
"""
import glob
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gates.f46 import build_cases as f46
from gates.f54.dry import parse
from gates.f74 import build as stage1
from opentsense import manifest
from opentsense.bench import tiling
from opentsense.bench.cases import CaseSet
from opentsense.bench.readings import read_chip

ROOT = stage1.ROOT
F54_WINDOWS = ROOT / "gates/f54/runs/main/windows.npz"
G100_LOC = ROOT / "gates/g100/runs/ibex-1400/power/ibex_loc.csv"
G100_TPU = ROOT / "gates/g100/runs/tpu-800/maps.npz"
LAYOUT_SEED, PLACE_SEED = 7402, 7404
IBEX = dict(n_core=13, pitch_um=76.726, idle_share=0.25)   # F54 floorplan.py
TPU = dict(n_core=10, pitch_um=97.448, idle_share=0.0)     # G99
CLOCK = 900 / 1400                                         # reports at 900 ps activity, layout clock 1,400 ps (F54)


def new_windows(hashed):
    """F54's parse of every f74-v2 window: (keys, dyn, leak) on G100's Ibex instance locations."""
    box, pos = parse.maps.read_locations(hashed(G100_LOC))
    keys, dyn, leak = [], [], []
    for p in stage1.PROGRAMS:
        for f in sorted(glob.glob(str(stage1.RUN / p / "power" / "w*.txt"))):
            d, lk, _, _ = parse.window(hashed(f), box, pos)
            keys.append(f"{p}/{Path(f).stem}"); dyn.append(d); leak.append(lk)
    return keys, np.array(dyn), np.array(leak)


def main(out_dir):
    t0 = time.perf_counter()
    out, sha = Path(out_dir), {}

    def hashed(path):
        sha[str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")] = manifest.file_sha256(path)
        return path

    hashed(__file__)
    progs, _, _, split_of, _ = f46.g109_inputs(hashed)
    train = [p for p in progs if split_of[p] == "train"]
    fresh = stage1.fresh_context(f46.g71_context(hashed), hashed)
    W = np.load(hashed(F54_WINDOWS))
    maps = tiling.core_maps(W["keys"], W["dyn"], W["leak"], CLOCK)
    maps.update(tiling.core_maps(*new_windows(hashed), CLOCK))
    tpu = np.load(hashed(G100_TPU))

    st, dark = fresh["stack"], fresh["dark"]
    nx, ny = st.grid
    cell = st.size_um[0] / nx
    r0, _, c0, _, _ = fresh["box"]
    rows = train + list(stage1.PROGRAMS)
    bot = tiling.place_cores(rows, maps, f46.mc.SEGS, cell_um=cell, origin=(r0, c0), shape=(ny, nx),
                             seed=PLACE_SEED, **IBEX)
    tops = {w: tiling.place_cores([w], {w: tpu[w][None]}, 1, cell_um=cell, origin=(r0, c0), shape=(ny, nx),
                                  seed=0, **TPU)[0] for w in f46.mc.TPU_WORKLOADS}
    rng = np.random.default_rng((stage1.CASE_SEED, 2))
    powers, P_bins, meta = [], [], []
    for i, b in enumerate(bot):
        w = f46.mc.TPU_WORKLOADS[rng.integers(3)]
        pm = {"top": dark + tops[w], "bot": dark + b}
        powers.append(pm)
        P_bins.append([M.reshape(f46.mc.NBIN, ny // f46.mc.NBIN, f46.mc.NBIN, nx // f46.mc.NBIN).sum((1, 3)).ravel()
                       for M in (pm["top"], pm["bot"])])
        meta.append((rows[i // f46.mc.SEGS], w))
    lay = np.random.default_rng(LAYOUT_SEED)
    fresh["sens"] = np.array([(i, *divmod(int(c), nx)) for i in range(len(fresh["dies"]))
                              for c in lay.choice(nx * ny, f46.mc.M_PER_DIE, replace=False)])
    split = ["train" if p in train else "test" for p, _ in meta]
    cs = f46.case_set(fresh, powers, P_bins, meta, rng, split, "fresh-all")

    built = {}
    out.mkdir(parents=True, exist_ok=True)
    for prof in stage1.PROFILES:
        path = out / f"fresh-all_{prof}.npz"
        read_chip(cs, prof, stage1.CHIP_SEED)[0].save(path)
        built[path.name] = CaseSet.load(path).sha256()
    bw = bot.sum((1, 2))
    summary = {"case_sets_sha256": built, "plumbing_K": fresh["plumb"],
               "rows": {"train": split.count("train"), "test": split.count("test")},
               "block_W": {"bot": [float(bw.min()), float(bw.max())],
                           "top": {w: float(t.sum()) for w, t in tops.items()}},
               "seeds": {"case": [stage1.CASE_SEED, 2], "layout": LAYOUT_SEED, "place": PLACE_SEED,
                         "chip": stage1.CHIP_SEED},
               "inputs_sha256": dict(sorted(sha.items())), "wall_s": round(time.perf_counter() - t0, 1)}
    manifest.write_json(summary, str(out / "build_all.json"))
    print({k: summary[k] for k in ("case_sets_sha256", "rows", "block_W", "wall_s")})


if __name__ == "__main__":
    main(sys.argv[1])
