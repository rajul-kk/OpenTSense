"""F69a: S2 cases with temperature-dependent leakage, and the linear estimators scored on them.
Usage (opentsense/): python gates/f69/dry/leak.py -> gates/f69/dry/out/{s2_leak0,s2_leak25}.npz, leak.json
"""
import contextlib
import os
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases as mc  # noqa: E402
from gates.g93 import stacks  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench import metrics  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.learned import REGISTRY  # noqa: E402

LINEAR = "gates/g109/runs/gated/s2.npz"
CPU_RUN = "gates/g81b/runs/g109-ibex-tt"   # G109 s2.json spec.cpu_run_dir
G109_SHA = "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
SHARE, TOL_K, MAX_IT, RUNAWAY_K = 0.25, 0.01, 50, 150.0
ESTS = ("field_model", "ridge_map", "bayes_ref")
N_REDRAW, SEED = 5, 169


def leaky_factor(share, settled, iters, ctx):
    """make_cases.factor_s whose case solves settle leakage at `share`; plumbing and bin-operator solves stay linear."""
    orig = mc.factor_s

    def factor_s(name, op_dir, hashed):
        stack, dies, solve, P_nom, box, ref = orig(name, op_dir, hashed)
        ctx["box"] = box
        calls = [0]

        def wrapped(powers):
            calls[0] += 1
            if calls[0] == 1 or all(sum(bool(np.any(p[d])) for d in dies) == 1 for p in powers):
                return solve(powers)
            dl = [stacks.leakage(p, share) for p in powers]
            P = [{d: dyn[d] + lk(None)[d] for d in dies} for dyn, lk in dl]
            T = solve(P)
            for it in range(1, MAX_IT + 1):
                if not np.isfinite(T).all() or T.max() >= RUNAWAY_K:
                    raise RuntimeError(f"leakage loop left the physical range at iteration {it}")
                P = [{d: dyn[d] + lk({e: stack.ambient_K + T[i, k] for k, e in enumerate(dies)})[d] for d in dies}
                     for i, (dyn, lk) in enumerate(dl)]
                Tn = solve(P)
                done = np.abs(Tn - T).max() < TOL_K
                T = Tn
                if done:
                    break
            else:
                raise RuntimeError(f"leakage loop did not settle in {MAX_IT} iterations")
            settled.extend(P)
            iters.append(it)
            return T
        return stack, dies, wrapped, P_nom, box, ref
    return factor_s


def build(share, out):
    settled, iters, ctx = [], [], {}
    orig = mc.factor_s
    mc.factor_s = leaky_factor(share, settled, iters, ctx)
    full = out + ".full.npz"
    try:
        with open(os.devnull, "w") as dn, contextlib.redirect_stdout(dn):   # its summary covers test rows
            info = mc.main(full, mc.spec_v2(os.path.join(ROOT, CPU_RUN), stack="s2"))
    finally:
        mc.factor_s = orig
    z = dict(np.load(full))
    os.remove(full)
    os.remove(os.path.splitext(full)[0] + ".json")
    bins = mc.bin_slices(*ctx["box"])
    dies = list(z["dies"])
    if len(settled) != len(z["split"]):
        raise RuntimeError(f"{len(settled)} settled maps for {len(z['split'])} cases")
    z["P"] = np.array([[[p[d][r, c].sum() for r, c in bins] for d in dies] for p in settled], np.float32)
    keep = np.flatnonzero(z["split"] != "test")
    n = len(z["split"])
    cs = CaseSet({k: (v[keep] if v.ndim and v.shape[0] == n and k != "R" else v) for k, v in z.items()})
    cs.save(out + ".npz")
    tot = z["P"][keep].sum((1, 2))
    return cs, {"iterations_max": int(max(iters)), "total_W_median": float(np.median(tot)), "cases": int(len(keep)),
                "plumbing_max_dT_K": info["plumbing_max_dT_K"]}


def train_cal(path):
    z = np.load(path)
    keep = np.flatnonzero(z["split"] != "test")
    n = len(z["split"])
    return CaseSet({k: (z[k][keep] if z[k].ndim and z[k].shape[0] == n and k != "R" else z[k]) for k in z.files})


def noise(cs):
    """Readings minus stored T (float32, so equal streams agree to ~1e-5 K)."""
    s = cs.sensors
    return cs.readings - cs.T[:, s[:, 0], s[:, 1], s[:, 2]]


def redraw(cs, rng):
    s = cs.sensors
    r = cs.T[:, s[:, 0], s[:, 1], s[:, 2]] + rng.normal(0.0, float(cs.noise_K), cs.readings.shape)
    return CaseSet({**cs.a, "readings": r})


def score(fit_cs, eval_cs, name):
    est = REGISTRY[name]()
    est.fit(fit_cs, fit_cs.idx("train"))
    ca = eval_cs.idx("cal")
    out = est.predict(eval_cs.public(ca))
    m = metrics.per_case(eval_cs.T[ca], out["T"], float(eval_cs.cell_um), eval_cs.P[ca], out.get("P"))
    g = eval_cs.group[ca]
    bur = np.flatnonzero(eval_cs.buried)
    agg = lambda v: float(np.mean([np.median(v[g == x]) for x in np.unique(g)]))
    res = {"peak_err_K": agg(m["peak_err_K"][:, bur].mean(1)), "rmse_K": agg(m["rmse_K"][:, bur].mean(1)),
           "per_die_peak_K": {str(eval_cs.dies[b]): agg(m["peak_err_K"][:, b]) for b in bur}}
    if out.get("P") is not None:
        res["pow_rel"] = agg(m["pow_rel"][:, bur].mean(1))
    return res


def classify(base, sd, frozen, refit):
    mat = lambda v: v - base > max(0.10 * base, 3 * sd)
    return "no effect" if not mat(frozen) else ("mismatch" if not mat(refit) else "class breaks")


def main():
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    lin = train_cal(os.path.join(ROOT, LINEAR))
    c0, b0 = build(0.0, os.path.join(OUT, "s2_leak0"))
    check0 = {k: bool(np.array_equal(c0.a[k], lin.a[k])) for k in ("T", "P", "R", "readings", "sensors", "split")}
    cl, bl = build(SHARE, os.path.join(OUT, "s2_leak25"))
    checks = {"share0_equals_g109_train_cal": all(check0.values()), "share0_fields": check0,
              "same_noise_stream": bool(np.allclose(noise(cl), noise(lin), atol=1e-4))}
    print("checks", checks, "build", bl, flush=True)
    if not (checks["share0_equals_g109_train_cal"] and checks["same_noise_stream"]):
        raise SystemExit("share 0 does not rebuild G109's train+cal rows or noise stream")
    if CaseSet.load(os.path.join(ROOT, LINEAR)).sha256() != G109_SHA:
        raise SystemExit(f"{LINEAR} content is not G109's S2 ({G109_SHA[:8]})")
    rng = np.random.default_rng(SEED)
    res, cls = {}, {}
    for n in ESTS:
        base = score(lin, lin, n)
        reps = [score(lin, redraw(lin, rng), n) for _ in range(N_REDRAW)]
        frozen, refit = score(lin, cl, n), score(cl, cl, n)
        keys = ("peak_err_K", "rmse_K") + (("pow_rel",) if "pow_rel" in base else ())
        sd = {k: float(np.std([r[k] for r in reps], ddof=1)) for k in keys}
        res[n] = {"base": base, "frozen": frozen, "refit": refit, "noise_sd": sd}
        cls[n] = {k: classify(base[k], sd[k], frozen[k], refit[k]) for k in keys}
        print(n, {a: {k: round(res[n][a][k], 4) for k in keys} for a in ("base", "frozen", "refit")}, cls[n], flush=True)
    out = {"inputs_sha256": {LINEAR: manifest.file_sha256(os.path.join(ROOT, LINEAR))}, "g109_sha256": G109_SHA,
           "share": SHARE, "build": bl, "checks": checks, "results": res, "classes": cls,
           "wall_s": round(time.time() - t0, 1)}
    manifest.write_json(out, os.path.join(OUT, "leak.json"))


if __name__ == "__main__":
    main()
