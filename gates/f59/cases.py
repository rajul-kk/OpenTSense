"""F59: G84's case sets on the BSPDN variants (variant.py), everything else G84's.

G84's `make_cases` is loaded here under its own module name and given F59's solvers in place of G71's operator
(`factor`, the g71 stack) and G109's S2 capture (`factor_s`); `main` and every power, split and sensor rule run
unchanged. The case set's own `plumbing_max_dT_K` (g71) still compares with G71's frontside fields, so it is not a
check here: `plumbing` below solves the captured seed-0 / nominal power with F59's solver and compares it with the
variant's own PACT solve (ref.npz).

Usage (repo root): python gates/f59/cases.py <op root> <out dir> v1-g71 v2-g71 v2-s2
"""
import dataclasses
import importlib.util
import json
import os
import sys

import numpy as np
import scipy.sparse as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f59 import variant  # noqa: E402
from gates.g93 import stacks  # noqa: E402

_spec = importlib.util.spec_from_file_location("f59_make_cases", os.path.join(ROOT, "gates", "g84", "make_cases.py"))
make_cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_cases)


def _op(op_dir, name, p):
    """The capture's meta, matrix and reference, after checking it is this stack's BSPDN arm with these parameters
    and that its files are the ones it recorded."""
    meta = json.load(open(os.path.join(op_dir, "meta.json")))
    want = {"stack": name, "variant": "bspdn", "params": {**variant.DEFAULTS, **p}}
    if {k: meta.get(k) for k in want} != want:
        raise SystemExit(f"{op_dir} is not the {name} BSPDN arm {p}")
    for f, k in (("pact.A.npz", "pact_A_sha256"), ("ref.npz", "ref_sha256")):
        if make_cases.manifest.file_sha256(os.path.join(op_dir, f)) != meta[k]:
            raise SystemExit(f"{op_dir}/{f} differs from its recorded sha256")
    return meta, sp.load_npz(os.path.join(op_dir, "pact.A.npz")), np.load(os.path.join(op_dir, "ref.npz"))


def solvers(op_root, **p):
    """F59's replacements for make_cases.factor and make_cases.factor_s, reading the arm's capture (op_dir)."""
    def factor():
        meta, A, _ = _op(variant.op_dir(op_root, "g71", **p), "g71", p)
        st, _ = variant.build("g71", **p)
        return make_cases._make_solver(st, A, meta["src"])

    def factor_s(name, op_dir, hashed):
        d = variant.op_dir(op_root, name, **p)
        for f in ("meta.json", "pact.A.npz", "ref.npz"):
            hashed(os.path.join(d, f))
        meta, A, ref = _op(d, name, p)
        st, P_nom = variant.build(name, **p)
        j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
        stack, dies, solve = make_cases._make_solver(st, A, meta["src"])
        return stack, dies, solve, P_nom, (i0, i1, j0, j1), ref
    return factor, factor_s


def plumbing(op_root, name, **p):
    """Max |dT| (K) per die: F59's solver on the captured power against the variant's own PACT solve."""
    factor, factor_s = solvers(op_root, **p)
    if name == "g71":
        stack, dies, solve = factor()
        _, P = variant.build("g71", **p)
        ref = _op(variant.op_dir(op_root, "g71", **p), "g71", p)[2]
    else:
        stack, dies, solve, P, _, ref = factor_s(name, None, lambda f: f)
    T = solve([P])[0]
    return {d: float(np.abs(T[i] - ref[d]).max()) for i, d in enumerate(dies)}


G109_CPU = os.path.join(ROOT, "gates", "g81b", "runs", "g109-ibex-tt")   # G109's (so G110's) v2 CPU run
G71_PINS = ("gates/g71/runs/main/3d/operator/pact.A.npz", "gates/g71/runs/main/3d_fields.npz")   # not read here


def build(op_root, out, which, **p):
    """which: 'v1-g71' (G84's v1, G107's case set) or 'v2-<stack>' (G110's); op_root None builds the frontside
    parent through the same path (it must equal the parent's sha256). The BSPDN case set's record is rewritten to
    name what ran (L95): G71's operator and fields dropped, F59's operator, code and own plumbing check added."""
    ver, stack = which.split("-")
    spec = make_cases.spec_v1() if ver == "v1" else make_cases.spec_v2(G109_CPU, stack)
    if op_root is None:                           # frontside: G84's own solvers, the parent's case set (control)
        return make_cases.main(out, spec)
    op = variant.op_dir(op_root, stack, **p)
    if stack != "g71":                            # the record names F59's capture, not G109's
        spec = dataclasses.replace(spec, op_dir=op)
    saved = make_cases.factor, make_cases.factor_s
    make_cases.factor, make_cases.factor_s = solvers(op_root, **p)
    try:
        info = make_cases.main(out, spec)
    finally:                                      # G84's own solvers back, so a later frontside build is G84's
        make_cases.factor, make_cases.factor_s = saved
    files = [os.path.join(op, f) for f in ("meta.json", "pact.A.npz", "ref.npz")] + [
        os.path.join(HERE, "variant.py"), os.path.abspath(__file__), os.path.join(ROOT, "gates/g93/stacks.py")]
    pins = {k: v for k, v in info["inputs_sha256"].items() if k not in G71_PINS}
    pins.update({make_cases._rel(f): make_cases.manifest.file_sha256(f) for f in files})
    info.update(inputs_sha256=dict(sorted(pins.items())), plumbing_max_dT_K=plumbing(op_root, stack, **p),
                f59={"variant": "bspdn", "params": {**variant.DEFAULTS, **p}, "op_dir": make_cases._rel(op)})
    make_cases.manifest.write_json(info, os.path.splitext(out)[0] + ".json")
    return info


if __name__ == "__main__":
    root, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for w in sys.argv[3:]:
        print(w, "plumbing", build(root, os.path.join(out, f"{w}.npz"), w)["plumbing_max_dT_K"], flush=True)
