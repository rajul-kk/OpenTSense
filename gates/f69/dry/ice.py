"""F69b / F70: G109's S2 cases re-solved in 3D-ICE: fixed k (baseline), k(T) with leakage, and a cold plate.
Usage (in opentsense:g94b, repo root): python gates/f69/dry/ice.py <arm>[,<arm>...] [split, default cal]
  -> gates/f69/dry/out/ice/s2_<arm>_<split>.npz (per-case cache in out/ice/cache/<arm>/)
"""
import contextlib
import dataclasses
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases as mc  # noqa: E402
from gates.g93 import stacks  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.stack import model  # noqa: E402
from opentsense.thermal import run  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "ice")
SHARE = 0.25
CPU_RUN = "gates/g81b/runs/g109-ibex-tt"   # G109 s2.json spec.cpu_run_dir
PLATE = dict(flow_ml_min=1000.0, height_um=1000.0, channel_um=100.0, wall_um=100.0, wall_material="copper",
             h_top=1.5e4, h_bottom=1.5e4)   # gates/g93/sens/coldplate.py, 1 L/min


def recorded_build(path):
    """G109's S2 build (linear PACT operator) plus every case's power maps, in case order, and the die box."""
    rec, ctx = [], {}
    orig = mc.factor_s

    def factor_s(name, op_dir, hashed):
        stack, dies, solve, P_nom, box, ref = orig(name, op_dir, hashed)
        ctx.update(box=box, dies=dies)
        calls = [0]

        def wrapped(powers):
            calls[0] += 1
            if calls[0] > 1 and not all(sum(bool(np.any(p[d])) for d in dies) == 1 for p in powers):
                rec.extend(powers)
            return solve(powers)
        return stack, dies, wrapped, P_nom, box, ref
    mc.factor_s = factor_s
    try:
        with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):   # its summary covers test rows
            mc.main(path, mc.spec_v2(os.path.join(ROOT, CPU_RUN), stack="s2"))
    finally:
        mc.factor_s = orig
    return rec, ctx


def solver(arm):
    """power dict -> (rise maps {die: (ny, nx)}, power actually dissipated)."""
    st, _ = stacks.build("s2", 500.0)
    at = run.stack_at(st, {l.name: stacks.LEAK_T_REF_K for l in st.layers})
    if arm == "plate":
        at = dataclasses.replace(at, coldplate=model.ColdPlate(**PLATE)).validate()

    def solve(P, wd):
        if arm == "kT_leak":
            dyn, leak = stacks.leakage(P, SHARE)
            T, _ = run.solve_kT(run.run_3dice, st, dyn, wd, leak=leak)
            P = {d: dyn[d] + leak(T)[d] for d in dyn}
        else:
            T = run.run_3dice(at, P, wd)
        return {d: T[d] - st.ambient_K for d in T}, P
    return solve


def main(arms, split="cal"):
    os.makedirs(OUT, exist_ok=True)
    full = os.path.join(OUT, "_linear_full.npz")
    rec, ctx = recorded_build(full)
    z = dict(np.load(full))
    os.remove(full)
    os.remove(os.path.splitext(full)[0] + ".json")
    n, dies = len(z["split"]), ctx["dies"]
    if len(rec) != n:
        raise RuntimeError(f"{len(rec)} recorded power maps for {n} cases")
    i0, i1, j0, j1 = ctx["box"]
    bins = mc.bin_slices(i0, i1, j0, j1)
    rows = np.flatnonzero(z["split"] == split)
    s = z["sensors"]
    noise = z["readings"] - z["T"][:, s[:, 0], s[:, 1], s[:, 2]]
    for arm in arms.split(","):
        solve, cache = solver(arm), os.path.join(OUT, "cache", arm)
        os.makedirs(cache, exist_ok=True)
        T, P = z["T"][rows].astype(np.float64), z["P"][rows].copy()
        for k, i in enumerate(rows):
            f = os.path.join(cache, f"{i}.npz")
            if not os.path.exists(f):
                with tempfile.TemporaryDirectory() as wd:
                    rise, Pd = solve(rec[i], wd)
                np.savez(f, T=np.stack([rise[d] for d in dies]),
                         P=np.array([[Pd[d][r, c].sum() for r, c in bins] for d in dies]))
            c = np.load(f)
            T[k], P[k] = c["T"][:, i0:i1, j0:j1], c["P"]
            print(arm, split, f"{k + 1}/{len(rows)}", flush=True)
        a = {key: (v[rows] if v.ndim and v.shape[0] == n and key != "R" else v) for key, v in z.items()}
        a.update(T=T.astype(np.float32), P=P.astype(np.float32),
                 readings=T[:, s[:, 0], s[:, 1], s[:, 2]] + noise[rows])
        CaseSet(a).save(os.path.join(OUT, f"s2_{arm}_{split}.npz"))


if __name__ == "__main__":
    main(*sys.argv[1:])
