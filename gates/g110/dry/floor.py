"""G110 dry floor: grouped 5-fold CV inside train (12 programs) on G109's g71 and S2 sets. Never test, never S4.

    python gates/g110/dry/floor.py OUT_DIR

Per stack and fold seed (0, 1, 2) every estimator is fitted on four folds of train and predicts the fifth, so each
train case gets one out-of-fold prediction. One unit = one (stack, seed) npz of per-case metrics; done units are
skipped (A17). `summary.json` then holds, per contrast on the primary die, the mean-over-groups difference per fold
seed (and per MLP seed), its SD across those reruns (the floor) and the between-program SD (12 groups).
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds

SETS = {"g71": "bot", "s2": "base"}     # stack -> primary (buried) die
NAMES = ("average", "field_model", "bayes_power", "bayes_lw", "bayes_ref", "ridge_map", "ridge_map_a10000",
         "mlp", "mlp_s1", "mlp_s2")
SEEDS = (0, 1, 2)
KEYS = ("peak_err_K", "pow_rel")
FIELDS = metrics.METRICS + ("peak_hat",)     # predicted peak, for the ridge/field coincidence check


def oof(cs, names, seed):
    """Out-of-fold per-case metrics on train: {name: {metric: (n_train, D)}}, plus fit seconds per name."""
    tr = cs.idx("train")
    assert set(cs.split[tr]) == {"train"}
    fold = group_folds(cs.group[tr], 5, seed)
    out = {n: {k: np.full((len(tr), len(cs.dies)), np.nan) for k in FIELDS} for n in names}
    secs = dict.fromkeys(names, 0.0)
    for f in range(5):
        fit_i, te = tr[fold != f], fold == f
        for n in names:
            t0 = time.perf_counter()
            p = REGISTRY[n]().fit(cs, fit_i).predict(cs.public(tr[te]))
            secs[n] += time.perf_counter() - t0
            m = metrics.per_case(cs.T[tr[te]], p["T"], float(cs.cell_um), cs.P[tr[te]], p.get("P"))
            m["peak_hat"] = p["T"].reshape(int(te.sum()), len(cs.dies), -1).max(-1)
            for k in FIELDS:
                out[n][k][te] = m[k]
    return out, secs


def group_means(v, groups):
    med, _ = metrics.group_stats(v, groups)
    return med


def contrast(a, b, groups):
    """Mean over groups of (median a - median b), and the per-group differences."""
    ga, gb = group_means(a, groups), group_means(b, groups)
    d = np.array([ga[g] - gb[g] for g in sorted(ga) if g in gb])
    return float(d.mean()), d


def summarise(units, groups, die_i):
    """units: {seed: per-case dict}. Contrasts of every estimator pair the family can use, on the primary die."""
    mlps = [n for n in NAMES if n.startswith("mlp")]
    pairs = [(a, b) for a in NAMES for b in NAMES if a < b and not (a.startswith("mlp") and b.startswith("mlp"))]
    res = {}
    for k in KEYS:
        score = {n: [float(np.mean(list(group_means(u[n][k][:, die_i], groups).values()) or [np.nan]))
                     for u in units.values()] for n in NAMES}
        rows = {}
        for a, b in pairs:
            reps, between = [], []
            for u in units.values():
                for ma in (mlps if a == "mlp" else [a]):
                    for mb in (mlps if b == "mlp" else [b]):
                        e, d = contrast(u[ma][k][:, die_i], u[mb][k][:, die_i], groups)
                        reps.append(e)
                        between.append(float(d.std(ddof=1)) if len(d) > 1 else np.nan)
            if np.isfinite(reps).all():
                rows[f"{a} - {b}"] = {"effect": float(np.mean(reps)), "floor_sd": float(np.std(reps, ddof=1)),
                                      "reruns": len(reps), "between_program_sd": float(np.nanmean(between))}
        res[k] = {"score_per_seed": score, "contrasts": rows}
    d = np.median(np.abs(units[0]["ridge_map"]["peak_hat"] - units[0]["field_model"]["peak_hat"]), 0)
    res["coincidence_ridge_field"] = {"median_abs_peak_diff_K_per_die": [float(x) for x in d],
                                      "primary_coincides": bool(d[die_i] < 0.01)}
    return res


def main(out):
    os.makedirs(out, exist_ok=True)
    summary = {}
    for stack, die in SETS.items():
        path = ROOT / f"gates/g109/runs/gated/{stack}.npz"
        cs = CaseSet.load(path)
        tr = cs.idx("train")
        units = {}
        for seed in SEEDS:
            f = Path(out) / f"{stack}_seed{seed}.npz"
            if not f.exists():
                t0 = time.perf_counter()
                per, secs = oof(cs, NAMES, seed)
                np.savez_compressed(f, **{f"{n}/{k}": v for n, m in per.items() for k, v in m.items()})
                print(f"{stack} seed {seed}: {time.perf_counter() - t0:.0f} s "
                      + " ".join(f"{n}={s:.0f}" for n, s in secs.items()), flush=True)
            with np.load(f) as z:
                units[seed] = {n: {k: z[f"{n}/{k}"] for k in FIELDS} for n in NAMES}
        die_i = list(cs.dies).index(die)
        summary[stack] = {"die": die, "case_set_sha256": cs.sha256(), "n_train": len(tr),
                          "groups": len(np.unique(cs.group[tr])), **summarise(units, cs.group[tr], die_i)}
    with open(Path(out) / "summary.json", "w") as fh:
        json.dump(summary, fh, indent=1)
    manifest.write(str(Path(out) / "manifest.json"), {"script": "gates/g110/dry/floor.py", "seeds": list(SEEDS),
                                                    "estimators": list(NAMES)})
    print("wrote", Path(out) / "summary.json")


if __name__ == "__main__":
    main(sys.argv[1])
