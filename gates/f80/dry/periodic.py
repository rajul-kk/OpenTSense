"""F80 dry run: periodic runaway proof for on/off power on G95's LVT ibex (open3d-thermal a32 B2, ported onto thermal/network.py).

A step of implicit Euler maps higher temperatures to higher ones, so a field that one whole period does not raise anywhere
bounds every later period (safe); simulating up from a field below the periodic state past the cap proves runaway.
Usage (repo root): python -B gates/f80/dry/periodic.py <out.json> [windows, default k1; e.g. k0,k2,k3] [workers, default 2]
Finished jobs go to <out>.partial.jsonl as they end; a rerun with the same arguments skips them.
"""
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import scipy.sparse as sp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from gates.f79 import range_proof as f79  # noqa: E402
from opentsense.power.leaklib import TEMPS  # noqa: E402
from opentsense.thermal import electrothermal as et, network, runaway  # noqa: E402

T_HOT, CAP_K, TOL_K, EDGE_TOL = 358.15, 1000.0, 1e-7, 0.005
SETTLE_S, MIN_PERIODS, CHECK, MAX_PROBES, INNER = 1.2, 120, 5, 24, 500
DUTIES, PERIODS, STEPS = (0.5, 0.25), (0.01, 0.1), (40, 80)


def capacities(net):
    """Heat capacity per network node, J/K: cv x cell volume on every plane; interface and sink-film nodes hold none."""
    st, C = net.stack, np.zeros(net.n)
    cell = (st.size_um[0] * 1e-6 / net.nx) * (st.size_um[1] * 1e-6 / net.ny)
    for p, (layer, _, th) in enumerate(st.sublayers()):
        cv = np.vectorize(lambda m: st.materials[m].cv)(st.material_map(layer)).ravel()
        C[p * net.nx * net.ny:(p + 1) * net.nx * net.ny] = cv * th * 1e-6 * cell
    return C


class Stepper:
    """Implicit Euler on A x' = -A x + M^T P with dt = period / steps; x is the rise over ambient, tiles T = amb + M x."""

    def __init__(self, A, C, M, dyn, leak1, amb, period, steps):
        self.A, self.M, self.dyn, self.leak1, self.amb, self.steps = A, M, dyn, leak1, amb, steps
        self.c_dt = C * steps / period
        self.lu = network.factor(A + sp.diags(self.c_dt))
        self.B = self.lu.solve(M.T.toarray())
        self.Rb = M @ self.B

    def period(self, x, s, duty):
        """(field one period later, hottest tile in between; inf if a step's leakage did not settle)."""
        on, peak = round(duty * self.steps), 0.0
        for i in range(self.steps):
            free = self.lu.solve(self.c_dt * x)
            T = T0 = self.amb + self.M @ free
            p = self.dyn * self.steps / on if i < on else 0.0  # the actual on-fraction, so the average stays dyn
            for _ in range(INNER):  # up from the unpowered step: the lowest solution of this step
                P = s * self.leak1(np.minimum(T, CAP_K)) + p
                new = T0 + self.Rb @ P
                done = np.abs(np.minimum(new, CAP_K) - np.minimum(T, CAP_K)).max() < TOL_K
                T = new
                if done:
                    break
            x = free + self.B @ P
            peak = max(peak, T.max() if done else np.inf)
        return x, peak

    def bump(self, x, s):
        """Positive direction that the steady loop linearised at x keeps positive (None if it does not)."""
        T = self.amb + self.M @ x
        slope = s * (self.leak1(T + 0.5) - self.leak1(T)) / 0.5
        w = network.factor(self.A - self.M.T @ sp.diags(slope) @ self.M).solve(self.M.T @ np.ones(self.M.shape[0]))
        return w / w.max() if w.min() > 0 else None


def probe(st, s, duty, start, period):
    """('safe' | 'runaway' | 'open', last iterate). start must lie at or below the scale's periodic state."""
    x, d_old = start.copy(), None
    for k in range(1, max(int(np.ceil(SETTLE_S / period)), MIN_PERIODS) + 1):
        new, peak = st.period(x, s, duty)
        if np.isfinite(peak) and peak > CAP_K:
            return "runaway", new
        d = np.abs(new - x).max()
        if k % CHECK == 0 or d < TOL_K:
            rate = min(d / d_old, 0.999) if d_old else 0.0
            x0 = new + (new - x) * rate / (1 - rate)  # a guess; only the check below makes it a bound
            w = st.bump(x0, s) if (st.amb + st.M @ x0).max() < CAP_K else None
            if w is not None:
                x0 = x0 + 0.5 * w
                x1, peak1 = st.period(x0, s, duty)
                if peak1 < CAP_K and np.all(x1 <= x0 - 10 * TOL_K):
                    return "safe", new
        x, d_old = new, d
    return "open", x


def bracket(st, duty, period, lo, hi):
    """(largest proven-safe scale, smallest proven-runaway scale, every probe), by geometric bisection to EDGE_TOL.
    An open probe ends the search from above like a runaway one but is not counted as runaway."""
    seen, zero = {}, np.zeros(st.A.shape[0])
    safe_s, top, field, s = None, None, zero, lo
    while len(seen) < MAX_PROBES:
        v, x = probe(st, s, duty, field, period)  # field: a safe smaller scale's iterate, below this scale's state
        seen[float(s)] = v
        if v == "safe":
            safe_s, field = s, x
        elif safe_s is None:
            s /= 3
            continue
        else:
            top = s
        if top is None:
            s = hi if s < hi else s * 1.21
        elif top / safe_s - 1 <= EDGE_TOL:
            break
        else:
            s = np.sqrt(safe_s * top)
    bad = [k for k, v in seen.items() if v == "runaway" and (safe_s is None or k > safe_s)]
    return safe_s, min(bad, default=None), seen


def job(args):
    """Steady limits at average and peak power, then the periodic bracket for each duty, at one period and step count."""
    window, period, steps = args
    t0 = time.perf_counter()
    net, cases = f79.load()
    L, dyn, tl = cases[window]
    t = net.tiles()
    M = sp.csr_matrix((np.ones(len(t)), (np.arange(len(t)), t)), shape=(len(t), net.n))
    A = net.matrix()
    R = f79.reduce(A, M)[0]
    base = et.LeakModel(TEMPS, L, tl, len(dyn), 1.0)

    def limit(d):
        lo, hi, _ = runaway.critical_scale(R, d, lambda s: et.LeakModel(TEMPS, L, tl, len(dyn), s), T_HOT,
                                           1e-3, 1e3, 1e-4, max_it=400)
        return [lo, hi]

    st = Stepper(A, capacities(net), M, dyn, base.tiles, T_HOT, period, steps)
    avg, rows = limit(dyn), []
    for duty in DUTIES:
        peak = limit(dyn / duty)
        t1 = time.perf_counter()
        safe_s, bad_s, seen = bracket(st, duty, period, peak[0], 1.1 * avg[1])
        rows.append({"window": window, "duty": duty, "period_s": period, "steps": steps, "steady_average": avg,
                     "steady_peak": peak, "periodic_safe": safe_s, "periodic_runaway": bad_s,
                     "verdicts": sorted(seen.items()), "row_s": time.perf_counter() - t1})
        print(json.dumps(rows[-1]), flush=True)
    return rows, time.perf_counter() - t0


def sha(path):
    return hashlib.sha256(open(os.path.join(ROOT, path), "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def pins(windows):
    """SHA-256 (LF bytes) of every file the run reads."""
    files = [f79.STACK, f79.LOC, "gates/f79/range_proof.py", "gates/f80/dry/periodic.py", "opentsense/thermal/network.py",
             "opentsense/thermal/electrothermal.py", "opentsense/thermal/runaway.py"]
    files += [f"{f79.RUN}/power/{w}_{T}.txt" for w in windows for T in TEMPS]
    return {p: sha(p) for p in files}


def main(out, windows="k1", workers="2"):
    if os.path.exists(out):
        raise FileExistsError(f"{out} exists; use a new name")
    assert all(d * k == round(d * k) for d in DUTIES for k in STEPS), "on-time must be whole steps"
    wins = windows.split(",")
    before, part = pins(wins), out + ".partial.jsonl"
    done = [json.loads(line) for line in open(part, encoding="utf-8")] if os.path.exists(part) else []
    have = {(r["window"], r["period_s"], r["steps"]) for d in done for r in d["rows"]}
    jobs = [(w, p, k) for w in wins for p in PERIODS for k in STEPS if (w, p, k) not in have]
    with ProcessPoolExecutor(int(workers)) as ex, open(part, "a", encoding="utf-8", newline="\n") as log:
        for fut in as_completed([ex.submit(job, j) for j in jobs]):
            rows, wall = fut.result()
            done.append({"rows": rows, "job_s": wall})
            log.write(json.dumps(done[-1], allow_nan=False) + "\n")
            log.flush()
    after = pins(wins)
    doc = {"rows": [r for d in done for r in d["rows"]], "job_s": [d["job_s"] for d in done], "pins_sha256_lf": before,
           "pins_unchanged": before == after, "cap_K": CAP_K, "T_amb_K": T_HOT, "min_periods": MIN_PERIODS}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
