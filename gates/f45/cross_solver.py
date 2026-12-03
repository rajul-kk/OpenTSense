"""F45 cross-solver world: G109-v2 g71 cases with truth from 3D-ICE (G71 stack as built), R from PACT. Docker.

Steady 3D-ICE is linear in power and the 400 case maps span 4 (top) + 17 (bot) dimensions, so truth is built from 21
basis solves on actual case maps; 3 cases are also solved directly as the linearity proof (A15)."""
import json
import os
import sys
import tempfile
import time

import numpy as np
import scipy.linalg as sl

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f44.build import CPU_RUN
from gates.g84 import make_cases
from opentsense import manifest
from opentsense.thermal import run

OUT = os.path.join(HERE, "runs", "cases", "ice_r13_h1.npz")
CALLS = [1, 100, 100, 100, 100, 100, 100]      # make_cases g71: plumbing map, 4 case batches, 2 bin-basis batches
CASE_CALLS = (2, 3, 4, 5)
CHECK = (0, 157, 311)                          # cases solved directly
TOL_K = 1e-3                                   # PACT basis algebra (exact up to float)
TMAP_Q_K = 5e-4                                # 3D-ICE Tmap prints 3 decimals: each map value is off by up to this


def ice_solve(st, powers):
    """(n, D, ny, nx) 3D-ICE steady rise for a list of {die: (ny, nx) W}."""
    out = []
    for p in powers:
        with tempfile.TemporaryDirectory() as td:
            T = run.run_3dice(st, p, td)
        out.append([T[d.name] - st.ambient_K for d in st.dies])
    return np.array(out)


def build_cases(solve_cases, out):
    """make_cases g71 v2 into out, with the case solves replaced by solve_cases(powers); PACT elsewhere."""
    st, dies, pact = make_cases.factor()
    calls = []

    def solve(powers):
        calls.append(len(powers))
        return solve_cases(powers) if len(calls) in CASE_CALLS else pact(powers)

    orig = make_cases.factor
    make_cases.factor = lambda: (st, dies, solve)
    try:
        info = make_cases.main(out, make_cases.spec_v2(cpu_run_dir=CPU_RUN, stack="g71"))
    finally:
        make_cases.factor = orig
    if calls != CALLS:
        raise RuntimeError(f"make_cases solve calls {calls}, expected {CALLS}")
    return info


def basis(maps):
    """(n, ny*nx) maps -> (pivot rows spanning them, (n, r) coefficients, max relative residual)."""
    _, R, piv = sl.qr(maps.T, mode="economic", pivoting=True)
    s = np.abs(np.diag(R))
    rows = np.sort(piv[: int((s > s[0] * 1e-10).sum())])
    C = np.linalg.lstsq(maps[rows].T, maps.T, rcond=None)[0].T
    res = np.abs(C @ maps[rows] - maps).max() / np.abs(maps).max()
    return rows, C, float(res)


def main():
    if os.path.exists(OUT):
        print("exists", OUT)
        return
    st, dies, pact = make_cases.factor()
    t0 = time.time()
    recorded = []

    def record(powers):
        recorded.extend(powers)
        return pact(powers)

    with tempfile.TemporaryDirectory() as td:
        build_cases(record, os.path.join(td, "pass1.npz"))
    n, (ny, nx) = len(recorded), recorded[0][dies[0]].shape
    pieces, T_pact = [], np.zeros((n, len(dies), ny, nx))
    T_ice = np.zeros_like(T_pact)
    zero, l1 = np.zeros((ny, nx)), np.ones(n)    # quantisation bound: one direct map + sum |c| basis maps
    for d in dies:
        rows, C, res = basis(np.array([p[d].ravel() for p in recorded]))
        l1 += np.abs(C).sum(1)
        unit = [{dd: (recorded[k][d] if dd == d else zero) for dd in dies} for k in rows]
        T_ice += np.einsum("nr,rdyx->ndyx", C, ice_solve(st, unit))
        T_pact += np.einsum("nr,rdyx->ndyx", C, pact(unit))
        pieces.append({"die": d, "rank": len(rows), "basis_cases": rows.tolist(), "power_rel_residual": res})
        print(d, "rank", len(rows), "power residual", res, f"{time.time() - t0:.0f} s", flush=True)
    pact_direct = np.concatenate([pact(recorded[k:k + 100]) for k in range(0, n, 100)])
    direct = ice_solve(st, [recorded[k] for k in CHECK])
    check = {"pact_basis_vs_direct_max_K": float(np.abs(T_pact - pact_direct).max()),
             "ice_basis_vs_direct_max_K": {k: float(np.abs(T_ice[k] - direct[j]).max()) for j, k in enumerate(CHECK)},
             "ice_tmap_bound_K": {k: TMAP_Q_K * float(l1[k]) for k in CHECK},
             "ice_vs_pact_max_K": float(np.abs(T_ice - pact_direct).max())}
    print(check, flush=True)
    if check["pact_basis_vs_direct_max_K"] > TOL_K or any(
            check["ice_basis_vs_direct_max_K"][k] > check["ice_tmap_bound_K"][k] for k in CHECK):
        raise RuntimeError(f"basis reconstruction off by more than the PACT tolerance or the Tmap bound: {check}")
    if set(CHECK) & {k for p in pieces for k in p["basis_cases"]}:
        raise RuntimeError("a check case is a basis map, so its direct solve does not test linearity")

    it = iter(range(0, n, 100))

    def from_basis(powers):
        k = next(it)
        for a, b in zip(powers, recorded[k:k + len(powers)], strict=True):
            assert all(np.array_equal(a[d], b[d]) for d in dies), "make_cases not deterministic across passes"
        return T_ice[k:k + len(powers)]

    info = build_cases(from_basis, OUT)
    js = os.path.splitext(OUT)[0] + ".json"
    with open(js, encoding="utf-8") as fh:
        rec = json.load(fh)
    rec["world"] = {"name": "ice_r13_h1", "truth": "3D-ICE steady (basis of actual case maps), G71 stack as built",
                    "R": "PACT (G71 operator)", "basis": pieces, "check": check, "wall_s": round(time.time() - t0, 1)}
    rec["inputs_sha256"]["gates/f45/cross_solver.py"] = manifest.file_sha256(__file__)
    manifest.write_json(rec, js)
    print("ice_r13_h1", info["sha256"], f"{time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
