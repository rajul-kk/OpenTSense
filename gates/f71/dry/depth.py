"""F71 dry: S2 rebuilt with n DRAM core dies, its PACT operator captured, and F68's layout evaluation per depth.
Usage (opentsense/): capture in the image `python -B gates/f71/dry/depth.py capture 3 5 8 11`;
then on the host `python gates/f71/dry/depth.py run 3 5 8 11` -> gates/f71/dry/out/depth.json
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
from gates.g93 import stacks  # noqa: E402
from opentsense import manifest  # noqa: E402

CELL_UM = 500.0
OUT = os.path.join(HERE, "out")


def s2_n(n, cell_um=CELL_UM):
    """S2 with n core dies: S2's top die, n - 1 of its middle core dies, its base; every other parameter S2's."""
    p = {**stacks.INTERFACES, **stacks.BEOL, **stacks.PACKAGE["s2"]}
    full, _ = stacks.hbm_layers("", p)            # d0, ub0, d1, ub1, ..., d7, ub7, base
    top, ub, mid, base = full[0], full[1], full[2], full[-1]
    dies = [f"d{i}" for i in range(n)] + ["base"]
    layers = []
    for i, d in enumerate(dies):
        layers.append({**(top if i == 0 else base if d == "base" else mid), "name": d})
        if d != "base":
            layers.append({**ub, "name": f"ub{i}"})
    pl = stacks.plan("hbm3_base")
    g = stacks.grid_for(pl.size_um, cell_um)
    st, P = stacks.packaged("g93_s2_hbm" if n == 8 else f"f71_s2_n{n}", pl.size_um, cell_um,
                            [stacks.SPREADER, stacks.tim(p)] + layers, stacks.hbm_maps(g[::-1], dies, pl), p)
    if p["beol_um"] > 0:
        st = stacks.with_beol(st, P, p["beol_um"], p["beol_k"])
    return st, P


def check_identity():
    """The 8-core build equals G93's S2 layer for layer and map for map."""
    a, Pa = s2_n(8)
    b, Pb = stacks.build("s2", CELL_UM)
    if a != b or Pa.keys() != Pb.keys() or not all(np.array_equal(Pa[d], Pb[d]) for d in Pa):
        raise SystemExit("s2_n(8) differs from stacks.build('s2')")


def capture(n):
    """PACT operator for the n-core stack at 358.15 K, as gates/g109/capture_op.py."""
    from opentsense.thermal import run
    out = os.path.join(OUT, f"op-n{n}")
    st, P = s2_n(n)
    at = run.stack_at(st, {l.name: stacks.LEAK_T_REF_K for l in st.layers})
    os.makedirs(out, exist_ok=True)
    T, src = run.run_pact(at, P, out, capture=True, return_src=True)
    np.savez_compressed(os.path.join(out, "ref.npz"), **{d: T[d] - st.ambient_K for d in T})
    manifest.write_json({"n_core": n, "cell_um": CELL_UM, "T_ref_K": stacks.LEAK_T_REF_K, "grid": list(st.grid),
                         "src": src}, os.path.join(out, "meta.json"))
    print(f"n{n}: grid {st.grid} dies {len(src)}", flush=True)


def context(n, hashed=lambda f: f):
    """build_cases.s2_context for the n-core stack and its captured operator; `hashed` sees every file read."""
    import json
    import scipy.sparse as sp
    from gates.f46 import build_cases as bc
    from gates.g84 import make_cases as mc
    op = os.path.join(OUT, f"op-n{n}")
    for f in (os.path.abspath(__file__), stacks.__file__, os.path.join(ROOT, "configs/floorplans/hbm3_base.yaml")):
        hashed(f)
    meta = json.load(open(hashed(os.path.join(op, "meta.json")), encoding="utf-8"))
    st, P_nom = s2_n(n)
    j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
    stack, dies, solve = mc._make_solver(st, sp.load_npz(hashed(os.path.join(op, "pact.A.npz"))), meta["src"])
    ref = np.load(hashed(os.path.join(op, "ref.npz")))
    real = mc.factor_s
    mc.factor_s = lambda *a: (stack, dies, solve, P_nom, (i0, i1, j0, j1), ref)
    try:
        return bc.s2_context(hashed)
    finally:
        mc.factor_s = real


def run(ns):
    from gates.f46 import build_cases as bc
    from gates.f68.dry import layout2 as l2
    from gates.g84 import make_cases as mc
    check_identity()
    g109 = bc.g109_inputs(lambda f: f)
    progs, dyn, tl, split_of, med = g109
    res = {}
    for n in ns:
        t0 = time.time()
        ctx = context(n)
        if n == 8:
            bc.check_reproduces_g109(ctx, g109)      # exits unless the 8-core cases are G109's S2
        rng = np.random.default_rng(mc.SEED)
        powers, P_bins, meta = bc.workload_powers(ctx, progs, dyn, tl, med, rng)
        cs = bc.case_set(ctx, powers, P_bins, meta, rng, [split_of[m[0]] for m in meta], "f71")
        r = l2.evaluate(cs, cs.idx("train"), cs, cs.idx("cal"), l2.SEED)
        r.pop("rows")
        r["dies"], r["plumb_K"], r["wall_s"] = n + 1, max(ctx["plumb"].values()), round(time.time() - t0, 1)
        r["base_value"] = r["reference"]["k0"] / r["spread"][8]["median"]
        res[f"n{n}"] = r
        print(f"{n + 1} dies: k0 {r['reference']['k0']:.3f} g109_8 {r['reference']['g109_8']:.3f} "
              f"k8 median {r['spread'][8]['median']:.3f} ratio {r['base_value']:.2f} "
              f"rel k1/k2 {r['spread'][1]['rel']:.2f}/{r['spread'][2]['rel']:.2f} "
              f"pooled {({k: round(v, 3) for k, v in r['pooled'].items()})} {r['wall_s']} s", flush=True)
        manifest.write_json(res, os.path.join(OUT, "depth.json"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("capture", "run", "check"))
    ap.add_argument("n", nargs="*", type=int, default=[3, 5, 8, 11])
    a = ap.parse_args()
    if a.mode == "check":
        check_identity()
        print("s2_n(8) == stacks.build('s2')")
    for n in a.n if a.mode == "capture" else []:
        capture(n)
    if a.mode == "run":
        run(a.n)


if __name__ == "__main__":
    main()
