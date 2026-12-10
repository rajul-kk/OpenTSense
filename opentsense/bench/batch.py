"""Fit every estimator once on a training case set, then score every case file and tag into one table.

CLI: python -m opentsense.bench.batch <train.npz> <cases.npz ...> --out <dir> [--estimators a,b] [--split test]
     -> <dir>/table.csv (file, tag, die, estimator, metric, mean_group_median, mean_group_p90, groups)
"""
import argparse
import csv
import os

import numpy as np

from . import metrics
from .cases import CaseSet
from .learned import REGISTRY
from .report import extra, summarise

COLUMNS = ("file", "tag", "die", "estimator", "metric", "mean_group_median", "mean_group_p90", "groups")


def _same_layout(a, b):
    """The fits read sensors, dies, cell size, power bins and R from the training set, so a scored set must share them."""
    return (a.T.shape[1:] == b.T.shape[1:] and np.array_equal(a.sensors, b.sensors) and np.array_equal(a.dies, b.dies)
            and float(a.cell_um) == float(b.cell_um)
            and (not (a.has_power and b.has_power) or a.P.shape[1:] == b.P.shape[1:])
            and (not a.has_R or (b.has_R and np.array_equal(a.R, b.R))))


def batch(train, sets, names, split="test"):
    """Rows of COLUMNS for every (file, tag, die, estimator, metric); `sets` maps a file label to its CaseSet."""
    if not len(train.idx("train")):
        raise ValueError("the training set has no train cases")
    for label, cs in sets.items():
        if not _same_layout(train, cs):
            raise ValueError(f"{label}: grid, sensors, dies, cell size, power bins or R differ from the training set")
        if not len(cs.idx(split)):
            raise ValueError(f"{label}: no {split!r} cases")
    fitted = {n: REGISTRY[n]() for n in names}
    for est in fitted.values():
        est.fit(train, train.idx("train"))
    rows = []
    for label, cs in sets.items():
        te = cs.idx(split)
        for n, est in fitted.items():
            out = est.predict(cs.public(te))
            m = metrics.per_case(cs.T[te], out["T"], float(cs.cell_um), cs.P[te] if cs.has_power else None, out.get("P"))
            m.update(extra(cs.T[te], out["T"]))
            for die, by_tag in summarise(m, cs.dies, cs.group[te], cs.tag[te]).items():
                for tag, by_metric in by_tag.items():
                    for k, s in by_metric.items():
                        s = s or {}
                        rows.append((label, tag, die, n, k, s.get("mean_group_median"), s.get("mean_group_p90"), s.get("groups")))
    return rows


def main(argv=None):
    """Console entry point; returns None so the launcher exits 0. The default list needs scikit-learn (.[learned])."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("train")
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--estimators", default=",".join(REGISTRY))
    ap.add_argument("--split", default="test")
    a = ap.parse_args(argv)
    if len(set(a.cases)) < len(a.cases):
        raise SystemExit("a case file is given twice")
    sets = {p: CaseSet.load(p) for p in a.cases}
    rows = batch(CaseSet.load(a.train), sets, [n for n in a.estimators.split(",") if n], a.split)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "table.csv"), "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([COLUMNS, *rows])


if __name__ == "__main__":
    main()
