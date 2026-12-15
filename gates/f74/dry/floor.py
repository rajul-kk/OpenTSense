"""F74 dry noise floor (decision D5): per file, estimator and primary metric, the SD over group-fold seeds of the
group-CV error on the train rows only. Test rows are never fitted, predicted or read for a metric.
Usage (from opentsense/): python gates/f74/dry/floor.py <out.json> <cases.npz ...> [--seeds 0,1,2] [--estimators a,b]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds
from opentsense.bench.score import score

N_FOLDS = 4                                     # F46's dry probe
PRIMARY = ("peak_err_K", "pow_rel")             # protocol section 4: buried peak error and power error


def oof(cs, names, seed):
    """{estimator: {metric: (n_train,) out-of-fold value on the buried die}} for one fold seed."""
    tr = cs.idx("train")
    fold = group_folds(cs.group[tr], N_FOLDS, seed)
    bur = int(np.flatnonzero(cs.buried)[0])
    out = {n: {k: np.full(len(tr), np.nan) for k in PRIMARY} for n in names}
    for f in range(N_FOLDS):
        split = cs.split.copy()
        split[tr[fold == f]] = "cal"
        _, per = score(CaseSet(dict(cs.a, split=split)), names, split="cal", baseline=None,
                       estimators={n: REGISTRY[n]() for n in names})
        for n in names:
            for k in PRIMARY:
                out[n][k][fold == f] = per[n][k][:, bur]
    return out


def main(out, files, seeds, names):
    res = {"n_folds": N_FOLDS, "seeds": seeds, "metrics": list(PRIMARY), "files": {}}
    for path in files:
        t0 = time.perf_counter()
        cs = CaseSet.load(path)
        g = cs.group[cs.idx("train")]
        runs = [oof(cs, names, s) for s in seeds]
        m = {n: {k: [(metrics.summary(r[n][k], g) or {}).get("mean_group_median") for r in runs] for k in PRIMARY}
             for n in names}                    # None: the estimator gives no power, so pow_rel is undefined
        res["files"][Path(path).name] = {
            "sha256": cs.sha256(), "n_train": int(len(g)), "groups": int(len(np.unique(g))),
            "estimators": {n: {k: {"per_seed": v, "floor_sd": float(np.std(v, ddof=1))
                                   if len(v) > 1 and None not in v else None}
                               for k, v in m[n].items()} for n in names},
            "wall_s": round(time.perf_counter() - t0, 1)}
        manifest.write_json(res, out)
        print(Path(path).name, res["files"][Path(path).name]["wall_s"], "s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--estimators", default=",".join(REGISTRY))
    a = ap.parse_args()
    main(a.out, a.files, [int(s) for s in a.seeds.split(",")], a.estimators.split(","))
