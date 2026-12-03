"""F45 dry v6b: continuous calibration (blend) vs nearest grid pick, out of fold, on the dev worlds and nominal (null).

Per fold seed (0, 1, 2), grouped 5-fold inside train: ridge_map is fitted on four folds of all 18 grid worlds. A
quadratic surface in (log R'', log HTC) over the grid worlds' mean readings gives theta-hat for the scored world's
cal mean; the blend is the bilinear mix of the 4 bracketing grid models (T as predicted, P from readings re-centred
per model). Surfaces from the grid's train means (`blend_tr`) or cal means (`blend_cal`, like-for-like workloads).
g71 bot, train/cal only, never held-out worlds."""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f45 import worlds
from gates.f45.dry import dev_worlds
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds

NOMINAL, NAME, DIE, SEEDS = "r13_h1", "ridge_map", 1, (0, 1, 2)
METRICS = ("pow_rel", "peak_err_K")
ARMS = ("uncalibrated", "recentred", "nearest", "blend_tr", "blend_cal", "control_anti")
LR = np.log([worlds.TIERS[b][0] for b in worlds.BONDS])[::-1]      # ascending
LH = np.log(worlds.HTC_GRID)
GX, GY = np.meshgrid(np.linspace(LR[0], LR[-1], 401), np.linspace(LH[0], LH[-1], 281))


def name(i, j):
    return f"{worlds.BONDS[::-1][i]}_h{worlds.HTC_GRID[j]:g}"


def feats(x, y):
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)


def theta(y_grid, y_w):
    """Grid point of the quadratic mean-reading surface closest to y_w, (log R'', log HTC)."""
    ws = list(y_grid)
    X = feats(*np.array([np.log(worlds.GRID[w]) for w in ws]).T)
    coef = np.linalg.lstsq(X, np.array([y_grid[w] for w in ws]), rcond=None)[0]
    i = int((((feats(GX.ravel(), GY.ravel()) @ coef) - y_w) ** 2).sum(1).argmin())
    return GX.ravel()[i], GY.ravel()[i]


def weights(lr, lh):
    """{grid world: bilinear weight} of the cell bracketing (lr, lh); exactly one world at a grid node."""
    i = min(int(np.searchsorted(LR, lr, side="right")) - 1, len(LR) - 2)
    j = min(int(np.searchsorted(LH, lh, side="right")) - 1, len(LH) - 2)
    a, b = (lr - LR[i]) / (LR[i + 1] - LR[i]), (lh - LH[j]) / (LH[j + 1] - LH[j])
    w = {name(i, j): (1 - a) * (1 - b), name(i + 1, j): a * (1 - b), name(i, j + 1): (1 - a) * b, name(i + 1, j + 1): a * b}
    return {k: v for k, v in w.items() if v > 1e-12}


def shifted(pub, d):
    pub.readings = pub.readings - d
    return pub


def mix(fit, y_fit, wts, cs, idx, y_w):
    T = sum(v * fit[k].predict(cs.public(idx))["T"] for k, v in wts.items())
    P = sum(v * fit[k].predict(shifted(cs.public(idx), y_w - y_fit[k]))["P"] for k, v in wts.items())
    return {"T": T, "P": P}


def seed_run(grid, scored, seed):
    nom = grid[NOMINAL]
    tr, cal = nom.idx("train"), nom.idx("cal")
    fold = group_folds(nom.group[tr], 5, seed)
    y_cal = {w: cs.readings[cal].astype(np.float64).mean(0) for w, cs in (grid | scored).items()}
    out = {w: {a: {m: np.full(len(tr), np.nan) for m in METRICS} for a in ARMS} | {"theta": [], "near_pick": [], "anti_pick": []}
           for w in scored}
    for f in range(5):
        fit_i, te = tr[fold != f], fold == f
        fit = {w: REGISTRY[NAME]().fit(cs, fit_i) for w, cs in grid.items()}
        y_fit = {w: cs.readings[fit_i].astype(np.float64).mean(0) for w, cs in grid.items()}
        y_gcal = {w: y_cal[w] for w in grid}
        for w, cs in scored.items():
            y_w, idx = y_cal[w], tr[te]
            dist = {t: float(((y_fit[t] - y_w) ** 2).sum()) for t in grid}
            near = min(dist, key=dist.get)
            anti = max((t for t in dist if t not in (near, NOMINAL)), key=dist.get)
            th_tr, th_cal = theta(y_fit, y_w), theta(y_gcal, y_w)
            arms = {"uncalibrated": fit[NOMINAL].predict(cs.public(idx)),
                    "recentred": fit[NOMINAL].predict(shifted(cs.public(idx), y_w - y_fit[NOMINAL])),
                    "nearest": mix(fit, y_fit, {near: 1.0}, cs, idx, y_w),
                    "blend_tr": mix(fit, y_fit, weights(*th_tr), cs, idx, y_w),
                    "blend_cal": mix(fit, y_fit, weights(*th_cal), cs, idx, y_w),
                    "control_anti": mix(fit, y_fit, {anti: 1.0}, cs, idx, y_w)}
            for a, p in arms.items():
                m = metrics.per_case(cs.T[idx], p["T"], float(cs.cell_um), cs.P[idx], p.get("P"))
                for k in METRICS:
                    out[w][a][k][te] = m[k][:, DIE]
            out[w]["theta"].append([round(float(np.exp(v)), 3) for v in (*th_tr, *th_cal)])
            out[w]["near_pick"].append(near)
            out[w]["anti_pick"].append(anti)
    return out, nom.group[tr]


def main(out):
    t0 = time.perf_counter()
    grid = {w: CaseSet.load(worlds.case_path(w)) for w in worlds.GRID}
    scored = {w: CaseSet.load(worlds.case_path(w)) for w in dev_worlds.DEV} | {NOMINAL: grid[NOMINAL]}
    for cs in (grid | scored).values():
        assert np.array_equal(cs.split, grid[NOMINAL].split) and np.array_equal(cs.group, grid[NOMINAL].group)
    runs = {}
    for s in SEEDS:
        runs[s], g = seed_run(grid, scored, s)
        print(f"seed {s}: {time.perf_counter() - t0:.0f} s", flush=True)
    res = {}
    for w in scored:
        sc = {k: {a: [metrics.summary(runs[s][w][a][k], g)["mean_group_median"] for s in SEEDS] for a in ARMS}
              for k in METRICS}
        res[w] = {"truth": dev_worlds.DEV.get(w, worlds.GRID.get(w)), "score_per_seed": sc,
                  "theta_tr_cal": {s: runs[s][w]["theta"] for s in SEEDS},
                  "near_pick": {s: runs[s][w]["near_pick"] for s in SEEDS}, "anti_pick": {s: runs[s][w]["anti_pick"] for s in SEEDS},
                  "contrasts": {}}
        for k in METRICS:
            for base in ("recentred", "uncalibrated"):
                for a in ARMS:
                    if a != base:
                        d = np.subtract(sc[k][a], sc[k][base])
                        res[w]["contrasts"][f"{k}:{a}-{base}"] = {"mean": float(d.mean()), "sd": float(d.std(ddof=1))}
        c = res[w]["contrasts"]
        print(w, res[w]["truth"], {k: {a: round(c[f"{k}:{a}-recentred"]["mean"], 3) for a in ARMS if a != "recentred"}
                                   for k in METRICS}, flush=True)
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in
                            ["gates/f45/dry/blend.py", "gates/f45/dry/dev_worlds.py", "gates/f45/worlds.py",
                             "opentsense/bench/learned.py"]}
    res["case_sha256"] = {w: cs.sha256() for w, cs in (grid | scored).items()}
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
