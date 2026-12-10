"""F76: G84's pilot cases with the leakage-temperature loop folded into the truth.

Leakage per die is G92e's Ibex leakage-to-dynamic ratio for a kit (log-linear in T, `dry/leak_ratio.py`) times that
die's G71 block budget, spread evenly over its 1 mm active block and scaled by s. G84's stored rise is R @ P_dyn, so
the loop needs only the leakage: T = T_lin + Rb @ P_leak(T_amb + T_block), where Rb is the response of every cell to
unit power in each block cell, built once from G84's factorised PACT operator. rho is the spectral radius of the
loop's gain Rbb diag(dP_leak/dT) at each case's fixed point. Readings keep G84's noise draws (readings - truth at the
sensors); P gains the binned leakage.

Usage: build.py <out dir> <T_amb K> <label:kit:s> [...]     (kit ihp | asap7 | asap7_lvt; s=crit finds s*)
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases as g84  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.thermal.electrothermal import segment  # noqa: E402

CASES = os.path.join(ROOT, "gates/g84/runs/main/host/cases.npz")
BLOCK = slice(20, 40)                 # 1 mm active block at 1-2 mm on the 50 um grid
BLOCK_W = {"top": g84.TPU_BLOCK_W, "bot": g84.CPU_BLOCK_W}
TOL_K, MAX_IT, T_CAP_K = 1e-9, 1_000_000, 1000.0
CRIT_RTOL = 1e-4
BATCH = 50


def leak_ratio():
    """{kit: (temps_C, leakage / dynamic power)} from `record/leak_ratio.json` (written by `dry/leak_ratio.py`)."""
    d = json.load(open(os.path.join(HERE, "record", "leak_ratio.json")))
    return {k: (np.array(v["temps_C"], float), np.array(v["leak_over_dyn"], float)) for k, v in d.items()}


def block_cells(shape):
    """Flat (D, ny, nx) indices of each die's block cells, die by die."""
    D, ny, nx = shape
    ii, jj = np.meshgrid(np.arange(ny)[BLOCK], np.arange(nx)[BLOCK], indexing="ij")
    return np.concatenate([np.ravel_multi_index((np.full(ii.size, d), ii.ravel(), jj.ravel()), shape) for d in range(D)])


def response(solve, dies, shape, cache):
    """(D*ny*nx, n_block) K/W: every cell's rise for 1 W in each block cell (cached as .npy)."""
    if os.path.exists(cache):
        return np.load(cache)
    src = block_cells(shape)
    out = np.zeros((int(np.prod(shape)), len(src)))
    for b in range(0, len(src), BATCH):
        powers = []
        for k in src[b:b + BATCH]:
            m = np.zeros(shape); m.flat[k] = 1.0
            powers.append({d: m[di] for di, d in enumerate(dies)})
        out[:, b:b + BATCH] = solve(powers).reshape(len(powers), -1).T
    np.save(cache, out)
    return out


class Leak:
    """Leakage W per block cell (die-major) and its slope in T, for one kit and scale s."""

    def __init__(self, ratio, dies, s):
        self.t, self.lnr = ratio[0], np.log(ratio[1])
        ncell = (BLOCK.stop - BLOCK.start) ** 2
        self.c = s * np.repeat([BLOCK_W[str(d)] / ncell for d in dies], ncell)

    def __call__(self, T_K):
        k, w = segment(self.t, T_K - 273.15)
        return self.c * np.exp(self.lnr[k] + w * (self.lnr[k + 1] - self.lnr[k]))

    def slope(self, T_K):
        k, _ = segment(self.t, T_K - 273.15)
        return self(T_K) * (self.lnr[k + 1] - self.lnr[k]) / (self.t[k + 1] - self.t[k])


def fixed_point(Tb_lin, Rbb, leak, T_amb):
    """Block-cell fixed point of T = Tb_lin + Rbb @ leak(T_amb + T) from T = Tb_lin: (T, status, iterations)."""
    T = Tb_lin.copy()
    with np.errstate(over="ignore", invalid="ignore"):
        for it in range(1, MAX_IT + 1):
            Tn = Tb_lin + Rbb @ leak(T_amb + T)
            if not np.isfinite(Tn).all() or Tn.max() > T_CAP_K:
                return Tn, "runaway", it
            step = float(np.abs(Tn - T).max())
            T = Tn
            if step < TOL_K:
                return T, "converged", it
    return T, "not_converged", MAX_IT


def rho(T, Rbb, leak, T_amb):
    """Spectral radius of the loop gain Rbb diag(dP_leak/dT) at block temperatures T."""
    return float(np.abs(np.linalg.eigvals(Rbb * leak.slope(T_amb + T)[None, :])).max())


def critical_scale(Tb_lin, Rbb, ratio, dies, T_amb, lo=1.0, hi=1e5):
    """Largest s whose loop settles for these block temperatures, by bisection in log s."""
    def ok(s):
        st = fixed_point(Tb_lin, Rbb, Leak(ratio, dies, s), T_amb)[1]
        if st == "not_converged":
            raise RuntimeError(f"s={s:g}: not converged in {MAX_IT} iterations")
        return st == "converged"
    if not ok(lo) or ok(hi):
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    while hi / lo - 1 > CRIT_RTOL:
        mid = np.sqrt(lo * hi)
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo, hi


def binned(L, dies):
    """(n, D, nb) leakage per G84 power bin."""
    bins = g84.bin_slices(0, L.shape[2], 0, L.shape[3])
    return np.stack([np.stack([L[:, di, r, c].sum((1, 2)) for r, c in bins], 1) for di in range(len(dies))], 1)


def main(out, T_amb, specs):
    os.makedirs(out, exist_ok=True)
    cs = CaseSet.load(CASES)
    shape = cs.T.shape[1:]
    dies = [str(d) for d in cs.dies]
    cache = os.path.join(out, "Rb.npy")
    if not os.path.exists(cache):
        _, sdies, solve = g84.factor()
        if [str(d) for d in sdies] != dies:
            raise RuntimeError(f"solver dies {list(sdies)} differ from the case set's {dies}")
        Rb = response(solve, dies, shape, cache)
    else:
        Rb = np.load(cache)
    cells = block_cells(shape)
    Rbb = Rb[cells]
    T_lin = cs.T.reshape(cs.N, -1).astype(np.float64)
    hot = int(np.argmax(T_lin[:, cells].max(1)))
    ratios, log = leak_ratio(), {"T_amb_K": T_amb, "cases_sha256": cs.sha256(), "hottest_case": hot, "arms": {}}
    noise = cs.readings - T_lin[:, cs.flat_sensors]
    for spec in specs:
        label, kit, s = spec.split(":")
        t0 = time.perf_counter()
        if s == "crit":
            lo, hi = critical_scale(T_lin[hot, cells], Rbb, ratios[kit], dies, T_amb)
            log["arms"][label] = {"kit": kit, "s_lo": lo, "s_hi": hi, "s_star": float(np.sqrt(lo * hi)),
                                  "seconds": round(time.perf_counter() - t0, 1)}
            print(label, json.dumps(log["arms"][label]), flush=True)
            continue
        s = float(s)
        leak = Leak(ratios[kit], dies, s)
        T, Lb, rhos, its = T_lin.copy(), np.zeros((cs.N, len(cells))), np.zeros(cs.N), np.zeros(cs.N, int)
        for i in range(cs.N):
            Tb, st, its[i] = fixed_point(T_lin[i, cells], Rbb, leak, T_amb)
            if st != "converged":
                raise RuntimeError(f"{label} case {i}: {st} after {its[i]} iterations")
            Lb[i] = leak(T_amb + Tb)
            T[i] += Rb @ Lb[i]
            rhos[i] = rho(Tb, Rbb, leak, T_amb)
        L = np.zeros((cs.N, int(np.prod(shape)))); L[:, cells] = Lb
        L = L.reshape((cs.N,) + shape)
        a = dict(cs.a, T=T.reshape(cs.T.shape).astype(cs.T.dtype),
                 readings=(T[:, cs.flat_sensors] + noise).astype(cs.readings.dtype),
                 P=(cs.P + binned(L, dies)).astype(cs.P.dtype))
        CaseSet(a).save(os.path.join(out, f"cases_{label}.npz"))
        dT = (T - T_lin).reshape(cs.T.shape)
        log["arms"][label] = {"kit": kit, "s": s, "iterations_max": int(its.max()),
                              "rho": {"median": float(np.median(rhos)), "max": float(rhos.max())},
                              "extra_rise_K": {d: {"mean": float(dT[:, i].mean()), "max": float(dT[:, i].max())} for i, d in enumerate(dies)},
                              "leak_W_mean": {d: float(L[:, i].sum((1, 2)).mean()) for i, d in enumerate(dies)},
                              "seconds": round(time.perf_counter() - t0, 1)}
        np.save(os.path.join(out, f"rho_{label}.npy"), rhos)
        print(label, json.dumps(log["arms"][label]), flush=True)
    path = os.path.join(out, "loop.json")
    prev = json.load(open(path)) if os.path.exists(path) else {"arms": {}}
    prev["arms"].update(log["arms"])
    log["arms"] = prev["arms"]
    with open(path, "w") as fh:
        json.dump(log, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    main(sys.argv[1], float(sys.argv[2]), sys.argv[3:])
