"""F68 dry v2: the corrected design on cal (distinct layouts, shared noise per replicate, common pair set,
`hot_min`), checked against the merged bars before registration.
Usage (opentsense/): python gates/f68/dry/layout2.py -> gates/f68/dry/out/layout2.json
"""
import itertools
import os
import sys
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import metrics  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.estimate.field_model import GaussianField  # noqa: E402

CASES = "gates/f69/dry/out/s2_leak0.npz"   # G109 S2 train+cal only, equal to G109's rows (F69a check)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "layout2.json")
SEED, KS, N_LAYOUTS, N_REP = 268, (1, 2, 4, 8), 100, 4
SCORES = {"cert_K": -1, "hot_dist": -1, "hot_min": -1, "cover": -1, "random": -1}


def layouts(rng, cells):
    out, seen = [(0, -1, ())], set()
    for k in KS:
        j = 0
        while j < N_LAYOUTS:
            s = tuple(sorted(int(f) for f in rng.choice(cells, k, replace=False)))
            if (k, s) not in seen:
                seen.add((k, s))
                out.append((k, j, s))
                j += 1
    return out


def concordance(rows, score, sign):
    """Harrell's c over same-k pairs with untied error: 1 if the better score has the lower error, 0.5 on a score tie."""
    c = n = 0
    for a, b in itertools.combinations(rows, 2):
        if a["k"] != b["k"] or a["peak_err_K"] == b["peak_err_K"]:
            continue
        d = sign * (a[score] - b[score])
        c += 0.5 if d == 0 else float((d > 0) == (a["peak_err_K"] < b["peak_err_K"]))
        n += 1
    return c / n


def evaluate(fit, tr, ev, rows_ev, seed):
    """Layouts scored on `ev` rows `rows_ev` with the field model fitted on `fit` rows `tr` (scores use train only)."""
    cs = ev
    b = int(np.flatnonzero(cs.dies == "base")[0])
    ca = rows_ev
    D, ny, nx = cs.T.shape[1:]
    gf = GaussianField(energy=0.9999).fit(fit.T[tr].reshape(len(tr), -1))
    hot = np.unravel_index(fit.T[tr][:, b].mean(0).argmax(), (ny, nx))
    other = cs.sensors[cs.sensors[:, 0] != b]
    rng = np.random.default_rng(seed)
    lays = [(8, -1, tuple(int(y * nx + x) for y, x in cs.sensors[cs.sensors[:, 0] == b, 1:]))] + layouts(rng, ny * nx)
    E = rng.normal(0.0, float(cs.noise_K), (N_REP, len(ca), D, ny, nx))   # one noise field per replicate
    Tc = cs.T[ca].astype(np.float64)
    g = cs.group[ca]
    yy, xx = np.mgrid[:ny, :nx]
    rows = []
    for k, j, flat in lays:
        sens = np.concatenate([other, np.array([[b, f // nx, f % nx] for f in flat], int).reshape(-1, 3)])
        S = (sens[:, 0] * ny + sens[:, 1]) * nx + sens[:, 2]
        std = gf.posterior(S, np.zeros(len(S)), float(cs.noise_K)).std
        pk, prog = [], []
        for r in range(N_REP):
            y = (Tc + E[r])[:, sens[:, 0], sens[:, 1], sens[:, 2]]
            That = gf.posterior(S, y, float(cs.noise_K)).mean.reshape(len(ca), D, ny, nx)
            m = metrics.per_case(Tc, That, float(cs.cell_um))["peak_err_K"][:, b]
            prog.append([np.median(m[g == x]) for x in np.unique(g)])
            pk.append(np.mean(prog[-1]))
        s = np.array([(f // nx, f % nx) for f in flat]).reshape(-1, 2)
        dh = np.hypot(s[:, 0] - hot[0], s[:, 1] - hot[1]) if k else None
        rows.append({"k": k, "layout": j, "sites": [list(map(int, v)) for v in s], "peak_err_K": float(np.mean(pk)),
                     "peak_err_rep_K": [float(v) for v in pk],
                     "peak_err_prog_K": dict(zip(map(str, np.unique(g)), map(float, np.mean(prog, 0)))),
                     "cert_K": float(np.sqrt(np.mean(std[b * ny * nx:(b + 1) * ny * nx] ** 2))),
                     "hot_dist": float(dh.mean()) if k else None, "hot_min": float(dh.min()) if k else None,
                     "cover": float(np.hypot(yy[..., None] - s[:, 0], xx[..., None] - s[:, 1]).min(-1).mean()) if k else None,
                     "random": float(np.random.default_rng([seed, k, j + 1]).random()) if k else None})
    rand = [r for r in rows if r["layout"] >= 0]
    spread = {}
    for k in KS:
        v = np.array([r["peak_err_K"] for r in rand if r["k"] == k])
        p10, p50, p90 = np.quantile(v, [0.1, 0.5, 0.9])
        spread[k] = {"median": float(p50), "p10": float(p10), "p90": float(p90), "abs": float(p90 - p10),
                     "rel": float((p90 - p10) / p50)}
    pooled = {n: concordance(rand, n, sg) for n, sg in SCORES.items()}
    per_k = {k: {n: concordance([r for r in rand if r["k"] == k], n, sg) for n, sg in SCORES.items()} for k in KS}
    pre = all(spread[k]["rel"] >= 0.20 and spread[k]["abs"] >= 0.05 for k in (1, 2))
    bars = {"pooled_ge_0.70": pooled["cert_K"] >= 0.70,
            "margin_hot_dist_cover_ge_0.05": all(pooled["cert_K"] - pooled[n] >= 0.05 for n in ("hot_dist", "cover")),
            "margin_hot_min_ge_0.03": pooled["cert_K"] - pooled["hot_min"] >= 0.03,
            "every_k_ge_0.60": all(per_k[k]["cert_K"] >= 0.60 for k in KS)}
    return {"seed": seed, "train_hotspot": [int(hot[0]), int(hot[1])], "rows": rows, "spread": spread,
            "pooled": pooled, "per_k": per_k, "reference": {"k0": rows[1]["peak_err_K"], "g109_8": rows[0]["peak_err_K"]},
            "precondition": pre, "bars": bars, "pass": pre and all(bars.values())}


def report(res):
    spread, pooled, per_k = res["spread"], res["pooled"], res["per_k"]
    print("reference", {k: round(v, 3) for k, v in res["reference"].items()})
    for k, v in spread.items():
        print(f"k {k}: median {v['median']:.3f} p10 {v['p10']:.3f} p90 {v['p90']:.3f} abs {v['abs']:.3f} rel {v['rel']:.2f}")
    print("pooled", {n: round(v, 3) for n, v in pooled.items()})
    print("per k", {k: {n: round(x, 2) for n, x in v.items()} for k, v in per_k.items()})
    print("precondition", res["precondition"], "bars", res["bars"], "pass", res["pass"])


def main():
    t0 = time.time()
    cs = CaseSet.load(os.path.join(ROOT, CASES))
    if set(np.unique(cs.split)) != {"train", "cal"}:
        raise ValueError("expects a train+cal-only case set")
    res = {"inputs_sha256": {CASES: manifest.file_sha256(os.path.join(ROOT, CASES))},
           **evaluate(cs, cs.idx("train"), cs, cs.idx("cal"), SEED)}
    res["wall_s"] = round(time.time() - t0, 1)
    manifest.write_json(res, OUT)
    report(res)


if __name__ == "__main__":
    main()
