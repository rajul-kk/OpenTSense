"""F74 dry (draft "F75 recheck"): fresh-all's first train row, native TPU tiles and Ibex cores, in 3D-ICE at 50 and 25 um.
Usage (from opentsense/): python gates/f74/dry/recheck.py maps    (host)             -> gates/f74/dry/recheck/maps.npz
                          python gates/f74/dry/recheck.py solve   (in opentsense:g94b) -> .../T50.npz, T25.npz
                          python gates/f74/dry/recheck.py score   (host)             -> .../recheck.json
"""
import dataclasses
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "gates/f74/dry/recheck"
CASES = ROOT / "gates/f74/cases/fresh-all_ideal_gauss.npz"
FRESH_STACK = ROOT / "configs/stacks/f74_fresh.yaml"
FINE = 2
LIMIT_K = 1.0                                   # draft: the grid is revisited if the top peak moves more than this
DIES = ("top", "bot")


def maps():
    """Row 0's power maps at both grids, proven equal to the built row at 50 um and in total power at 25 um."""
    from gates.f46 import build_cases as f46
    from gates.f74 import build as stage1, build_all
    from opentsense.bench import tiling
    from opentsense.bench.cases import CaseSet
    from opentsense.stack import model

    cs = CaseSet.load(CASES)
    if cs.split[0] != "train":
        raise RuntimeError("row 0 is not a train row")
    st = model.load(FRESH_STACK)
    nx, ny = st.grid
    cell = st.size_um[0] / nx
    act = np.load(ROOT / "gates/g71/inputs/maps.npz")["act3"]
    r0, c0 = np.argwhere(act).min(0)
    dark = np.where(act, 0.0, 0.4 / (~act).sum())   # G84's off-block 0.4 W per die
    W = np.load(build_all.F54_WINDOWS)
    cores = tiling.core_maps(W["keys"], W["dyn"], W["leak"], build_all.CLOCK)
    w = f46.mc.TPU_WORKLOADS[np.random.default_rng((stage1.CASE_SEED, 2)).integers(3)]
    if w != str(cs.tpu_workload[0]):
        raise RuntimeError(f"TPU workload {w} is not row 0's {cs.tpu_workload[0]}")
    tpu = np.load(build_all.G100_TPU)
    P = {}
    for f in (1, FINE):
        kw = dict(cell_um=cell / f, origin=(f * r0, f * c0), shape=(f * ny, f * nx))
        bot = tiling.place_cores([str(cs.group[0])], cores, f46.mc.SEGS, seed=build_all.PLACE_SEED, **kw,
                                 **build_all.IBEX)[0]
        top = tiling.place_cores([w], {w: tpu[w][None]}, 1, seed=0, **kw, **build_all.TPU)[0]
        d = np.kron(dark, np.ones((f, f))) / f ** 2
        P[f] = {"top": d + top, "bot": d + bot}
    nb = f46.mc.NBIN
    bins = np.array([P[1][d].reshape(nb, ny // nb, nb, nx // nb).sum((1, 3)).ravel() for d in DIES], np.float32)
    if not np.array_equal(bins, cs.P[0]):
        raise RuntimeError("the 50 um maps do not rebuild fresh-all row 0")
    for d in DIES:
        if not np.isclose(P[FINE][d].sum(), P[1][d].sum(), rtol=1e-9, atol=0):
            raise RuntimeError(f"{d}: power differs between grids")
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / "maps.npz", **{f"{d}{g}": P[f][d] for f, g in ((1, 50), (FINE, 25)) for d in DIES})
    print("row 0 rebuilt:", str(cs.group[0]), w, flush=True)


def solve():
    """Both grids with F75's reduced sublayers (G71's own do not fit 3D-ICE at 25 um in a 3 GB container)."""
    from gates.f75.dry.grid import VERT
    from opentsense.stack import model
    from opentsense.thermal import run

    st = model.load(FRESH_STACK)
    st = dataclasses.replace(st, layers=[dataclasses.replace(l, n_sub=VERT[l.name]) for l in st.layers])
    nx, ny = st.grid
    M = np.load(OUT / "maps.npz")
    for g, f in ((50, 1), (25, FINE)):
        s = dataclasses.replace(st, grid=(f * nx, f * ny)).validate()
        with tempfile.TemporaryDirectory() as wd:
            T = run.run_3dice(s, {d: M[f"{d}{g}"] for d in DIES}, wd)
        np.savez(OUT / f"T{g}.npz", T=np.stack([T[d] for d in DIES]) - s.ambient_K)
        print(g, "um solved", flush=True)


def score():
    """Per-die peak change 25 vs 50 um and the grid rule."""
    from opentsense import manifest

    T50, T25 = (np.load(OUT / f"T{g}.npz")["T"] for g in (50, 25))
    D, ny, nx = T50.shape
    back = T25.reshape(D, ny, FINE, nx, FINE).mean((2, 4))
    res = {"row": 0, "limit_K": LIMIT_K, "dies": {}}
    for j, d in enumerate(DIES):
        res["dies"][d] = {"peak_rise_50_K": float(T50[j].max()), "peak_change_K": float(T25[j].max() - T50[j].max()),
                          "rms_50_vs_25_K": float(np.sqrt(((T50[j] - back[j]) ** 2).mean()))}
    res["revisit_grid"] = abs(res["dies"]["top"]["peak_change_K"]) > LIMIT_K
    manifest.write_json(res, str(OUT / "recheck.json"))
    print(res, flush=True)


if __name__ == "__main__":
    {"maps": maps, "solve": solve, "score": score}[sys.argv[1]]()
