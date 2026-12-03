"""F45 dry v5: out-of-fold leave-one-world-out calibration on the bond x HTC grid, ridge_map, g71 bot. Floor + control.

Per fold seed (0, 1, 2), grouped 5-fold inside train: ridge_map is fitted on four folds of every grid world and
predicts the fifth of the scored world. Two pick pools: `loo` (every other grid world) and `excl_htc` (pessimistic:
no world with the scored world's HTC, as the held-out worlds are off-grid in HTC). Control `anti`: the worst
reading match, never the pick or nominal. Train/cal only, never held-out worlds."""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f45 import worlds
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds

NOMINAL, NAME, DIE, SEEDS = "r13_h1", "ridge_map", 1, (0, 1, 2)
METRICS = ("pow_rel", "peak_err_K")
ARMS = ("recentred", "calibrated", "control_anti")


def shifted(pub, d):
    pub.readings = pub.readings - d
    return pub


def pools(w):
    others = [t for t in worlds.GRID if t != w]
    return {"loo": others, "excl_htc": [t for t in others if worlds.GRID[t][1] != worlds.GRID[w][1]]}


def predict(fit, y_fit, pick, pub, y_w):
    """Registered calibrated arm: T from the pick's model, P from the pick re-centred on the world's cal mean."""
    return {"T": fit[pick].predict(pub)["T"], "P": fit[pick].predict(shifted(pub, y_w - y_fit[pick]))["P"]}


def seed_run(grid, seed):
    """{world: {pool: {arm: {metric: (n_train,) bot}}, picks}} out-of-fold over train."""
    nom = grid[NOMINAL]
    tr = nom.idx("train")
    fold = group_folds(nom.group[tr], 5, seed)
    y_cal = {w: cs.readings[cs.idx("cal")].astype(np.float64).mean(0) for w, cs in grid.items()}
    scored = [w for w in grid if w != NOMINAL]
    out = {w: {p: {a: {m: np.full(len(tr), np.nan) for m in METRICS} for a in ARMS} | {"picks": [], "anti": []}
               for p in ("loo", "excl_htc")} for w in scored}
    for f in range(5):
        fit_i, te = tr[fold != f], fold == f
        fit = {w: REGISTRY[NAME]().fit(cs, fit_i) for w, cs in grid.items()}
        y_fit = {w: cs.readings[fit_i].astype(np.float64).mean(0) for w, cs in grid.items()}
        for w in scored:
            cs, y_w = grid[w], y_cal[w]
            for pool, cand in pools(w).items():
                dist = {t: float(((y_fit[t] - y_w) ** 2).sum()) for t in cand}
                pick = min(dist, key=dist.get)
                anti = max((t for t in dist if t not in (pick, NOMINAL)), key=dist.get)
                arms = {"recentred": fit[NOMINAL].predict(shifted(cs.public(tr[te]), y_w - y_fit[NOMINAL])),
                        "calibrated": predict(fit, y_fit, pick, cs.public(tr[te]), y_w),
                        "control_anti": predict(fit, y_fit, anti, cs.public(tr[te]), y_w)}
                for a, p in arms.items():
                    m = metrics.per_case(cs.T[tr[te]], p["T"], float(cs.cell_um), cs.P[tr[te]], p["P"])
                    for k in METRICS:
                        out[w][pool][a][k][te] = m[k][:, DIE]
                out[w][pool]["picks"].append(pick)
                out[w][pool]["anti"].append(anti)
    return out, nom.group[tr]


def score(v, g):
    return metrics.summary(v, g)["mean_group_median"]


def main(out):
    t0 = time.perf_counter()
    grid = {w: CaseSet.load(worlds.case_path(w)) for w in worlds.GRID}
    nom = grid[NOMINAL]
    for cs in grid.values():
        assert np.array_equal(cs.split, nom.split) and np.array_equal(cs.group, nom.group)
    runs = {}
    for s in SEEDS:
        runs[s], g = seed_run(grid, s)
        print(f"seed {s}: {time.perf_counter() - t0:.0f} s", flush=True)
    res = {}
    for w in runs[SEEDS[0]]:
        res[w] = {}
        for pool in ("loo", "excl_htc"):
            r = {"picks": {s: runs[s][w][pool]["picks"] for s in SEEDS},
                 "anti": {s: runs[s][w][pool]["anti"] for s in SEEDS}}
            for k in METRICS:
                sc = {a: [score(runs[s][w][pool][a][k], g) for s in SEEDS] for a in ARMS}
                gain = np.subtract(sc["calibrated"], sc["recentred"])          # negative favours calibrated
                ctrl = np.subtract(sc["control_anti"], sc["calibrated"])      # positive = control fails
                r[k] = {"score_per_seed": sc, "calibrated_minus_recentred": {"mean": float(gain.mean()),
                        "sd": float(gain.std(ddof=1))}, "control_minus_calibrated": {"mean": float(ctrl.mean()),
                        "sd": float(ctrl.std(ddof=1))}}
            res[w][pool] = r
        print(w, {p: {k: (round(res[w][p][k]["calibrated_minus_recentred"]["mean"], 3),
                          round(res[w][p][k]["control_minus_calibrated"]["mean"], 3)) for k in METRICS}
                  for p in res[w]}, flush=True)
    res["floor_sd_max_over_worlds"] = {p: {k: max(res[w][p][k]["calibrated_minus_recentred"]["sd"]
                                               for w in runs[SEEDS[0]]) for k in METRICS} for p in ("loo", "excl_htc")}
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in
                            ["gates/f45/dry/grid_oof.py", "gates/f45/worlds.py", "opentsense/bench/learned.py"]}
    res["case_sha256"] = {w: cs.sha256() for w, cs in grid.items()}
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    print("floor", res["floor_sd_max_over_worlds"], f"{res['wall_s']} s", flush=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
