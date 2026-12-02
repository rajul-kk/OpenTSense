"""Runaway boundary of the leakage-temperature loop (goal U4). Method: docs/code/thermal.md."""
from dataclasses import dataclass

import numpy as np

from . import electrothermal as _et
from .electrothermal import rho as _rho


@dataclass
class Outcome:
    status: str            # "converged", "runaway" or "not_converged"
    T: np.ndarray          # last iterate, K
    rho: float             # spectral radius at T (central difference; reported, not the verdict after picard_it > 0)
    iterations: int        # Newton iterations
    monotone: bool         # every Newton step was >= 0 in every tile (to round-off)
    rho_path: list         # rho at each iterate
    picard_it: int = 0     # fixed-point iterations run to check a Newton runaway (0: none needed)


def operator(R):
    """R as the loop uses it, round-off negatives set to 0."""
    R = np.asarray(R, float)
    if R.min() < -1e-12 * np.abs(R).max():
        raise ValueError("R has negative entries beyond round-off; the runaway tests need R >= 0")
    return np.maximum(R, 0.0)


def upper_solution(R, dyn, leak, T_amb, T, T_cap, h=0.5):
    """True if an upper solution U >= T at or below T_cap exists, so a fixed point exists below it."""
    _, D = _et.rho(R, leak, T, h)
    M = R * D[None, :]
    got = _et.perron(M) if np.all(np.isfinite(M)) and M.min() >= 0 and (M > 0).any(axis=1).all() else None
    x = got[2] / got[2].max() if got is not None else np.ones(len(T))
    with np.errstate(over="ignore", invalid="ignore"):
        for d in (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0):
            U = T + d * x
            if U.max() > T_cap:
                return False
            P = dyn + leak.tiles(U)
            HU = T_amb + R @ P
            slack = 64 * np.finfo(float).eps * (T_amb + R @ np.abs(P))     # rounding bound of H's sum
            if np.all(np.isfinite(HU)) and np.all(HU + slack <= U):
                return True
    return False


def lowest_fixed_point(R, dyn, leak, T_amb, tol=1e-9, max_it=100_000, T_cap=1000.0, h=0.5):
    """Fixed-point iteration T <- T_amb + R (dyn + P_leak(T)) from T_amb."""
    R = operator(R)
    if np.min(dyn) < 0 or np.any(np.diff(leak.ln[leak.pos], axis=1) < 0):
        raise ValueError("lowest_fixed_point needs dyn >= 0 and every leakage table non-decreasing in T")
    T = np.full(len(dyn), float(T_amb))
    with np.errstate(over="ignore", invalid="ignore"):
        for it in range(1, max_it + 1):
            Tn = T_amb + R @ (dyn + leak.tiles(T))
            finite = np.isfinite(Tn)
            if (Tn[finite] > T_cap).any():
                return "runaway", Tn, it
            if not finite.all():
                return "not_converged", Tn, it
            step = float(np.abs(Tn - T).max())
            T = Tn
            if step < tol:
                ok = upper_solution(R, dyn, leak, T_amb, T, T_cap, h)
                return ("converged" if ok else "not_converged"), T, it
    return "not_converged", T, max_it


def classify(R, dyn, leak, T_amb, tol=1e-9, max_it=100, h=0.5, picard_it=100_000, T_cap=1000.0):
    R = operator(R)
    n = len(dyn)
    T = np.full(n, float(T_amb))
    path, monotone = [], True

    def by_fixed_point(T, r, it):
        """Newton gave no certified operating point: the fixed-point iteration decides."""
        st, Tp, k = lowest_fixed_point(R, dyn, leak, T_amb, tol, picard_it, T_cap, h)
        if st == "converged":
            rp, _ = _et.rho(R, leak, Tp, h)
            return Outcome("converged", Tp, rp, it, monotone, path, k)
        return Outcome(st, T, r, it, monotone, path, k)

    for it in range(1, max_it + 1):
        r, D = _rho(R, leak, T, h)
        path.append(r)
        if r >= 1.0:
            return by_fixed_point(T, r, it)
        F = T - T_amb - R @ (dyn + leak.tiles(T))
        step = np.linalg.solve(np.eye(n) - R * D[None, :], -F)
        if not np.all(np.isfinite(step)):
            return by_fixed_point(T, r, it)
        monotone &= bool(step.min() >= -1e-9 * max(1.0, np.abs(T).max()))
        T = T + step
        if np.abs(step).max() < tol:
            r, _ = _rho(R, leak, T, h)
            path.append(r)
            # converged only with rho < 1 and an upper solution at or below T_cap; otherwise (the fold, a point above
            # a stable one Newton stepped over, one above T_cap, or no certificate) the fixed-point iteration decides
            if r < 1.0 and T.max() <= T_cap and upper_solution(R, dyn, leak, T_amb, T, T_cap, h):
                return Outcome("converged", T, r, it, monotone, path)
            return by_fixed_point(T, r, it)
    r = _rho(R, leak, T, h)[0] if np.all(np.isfinite(T)) else float("nan")
    path.append(r)
    return Outcome("not_converged", T, r, max_it, monotone, path)


def critical_scale_1tile(r_KW, dyn_W, c_W, a_perK, T_amb_K):
    """Analytic largest leakage scale c with a fixed point, for one tile."""
    Tc = T_amb_K + r_KW * dyn_W + 1.0 / a_perK
    return np.exp(-a_perK * (Tc - 273.15)) / (r_KW * a_perK)


def critical_scale(R, dyn, make_leak, T_amb, lo=1e-3, hi=1e3, rtol=1e-4, **kw):
    """Largest leakage scale with an operating point at or below T_cap, by bisection in log s."""
    if not 0 < lo < hi:
        raise ValueError(f"need 0 < lo < hi, got lo={lo:g}, hi={hi:g}")

    def status(s):
        st = classify(R, dyn, make_leak(s), T_amb, **kw).status
        if st == "not_converged":
            raise RuntimeError(f"scale {s:.6g}: not converged; raise max_it (Newton) or picard_it")
        return st
    if status(lo) != "converged" or status(hi) != "runaway":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    n = 2
    while hi / lo - 1 > rtol:
        mid = np.sqrt(lo * hi)
        if status(mid) == "converged":
            lo = mid
        else:
            hi = mid
        n += 1
    return lo, hi, n
