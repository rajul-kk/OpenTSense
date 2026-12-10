"""Score with the learned estimators and two extra metrics (max cell error, relative peak error).

CLI: opentsense-score CASES.npz --out DIR [--estimators a,b] [--split test] [--n-boot 10000]
     -> DIR/result.json, per_case.npz, manifest.json (as bench.score, plus EXTRA)
"""
import argparse
import json
import os

import numpy as np

from .. import manifest
from . import metrics
from . import score as base
from .cases import CaseSet
from .learned import REGISTRY

EXTRA = ("max_err_K", "peak_rel")


def extra(T_true, T_hat):
    """Arrays (n, D): the largest cell error (K) and the peak error over the true peak rise (T is a rise)."""
    n, D = T_true.shape[:2]
    t, h = T_true.reshape(n, D, -1), T_hat.reshape(n, D, -1)
    return {"max_err_K": np.abs(h - t).max(-1),
            "peak_rel": np.abs(h.max(-1) - t.max(-1)) / np.maximum(t.max(-1), 1e-30)}


def summarise(m, dies, groups, tags):
    """Group summaries of every metric in m, per die and per test tag (plus "all")."""
    keys = [k for k in metrics.METRICS + EXTRA if k in m]
    out = {}
    for di, die in enumerate(dies):
        out[str(die)] = {}
        for tag in ["all"] + sorted(set(tags.tolist())):
            sel = np.ones(len(tags), bool) if tag == "all" else tags == tag
            out[str(die)][tag] = {k: metrics.summary(m[k][sel, di], groups[sel]) for k in keys}
    return out


class _Kept:
    """An estimator that keeps its last prediction, so the extras use the same output bench.score scored."""

    def __init__(self, est):
        self.est, self.name, self.out = est, est.name, None

    def fit(self, cs, idx):
        return self.est.fit(cs, idx)

    def predict(self, pub):
        self.out = self.est.predict(pub)
        return self.out


def score(cs, names, split="test", baseline="average", n_boot=10000, estimators=None):
    """bench.score.score over classical and learned estimators, with EXTRA added to per-case and summaries."""
    names = list(names)
    kept = {n: _Kept(e) for n, e in (estimators or {}).items()}   # bench.score checks these keys and names
    kept.update({n: _Kept(REGISTRY[n]()) for n in names if n not in kept})
    res, per = base.score(cs, names, split, baseline, n_boot, kept)
    te = cs.idx(split)
    for n in names:
        e = extra(cs.T[te], kept[n].out["T"])
        per[n].update(e)
        for die, by_tag in summarise(e, cs.dies, cs.group[te], cs.tag[te]).items():
            for tag, s in by_tag.items():
                res["estimators"][n]["summary"][die][tag].update(s)
    return res, per


def main(argv=None):
    """Console entry point; returns None so the launcher exits 0."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cases")
    ap.add_argument("--estimators", default="average,field_model,bayes_power")
    ap.add_argument("--split", default="test")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n-boot", type=int, default=10000)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    cs = CaseSet.load(a.cases)
    res, per = score(cs, [n for n in a.estimators.split(",") if n], a.split, n_boot=a.n_boot)
    with open(os.path.join(a.out, "result.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    np.savez_compressed(os.path.join(a.out, "per_case.npz"), **{f"{e}/{k}": v for e, m in per.items() for k, v in m.items()})
    manifest.write(os.path.join(a.out, "manifest.json"), {"case_set_sha256": res["case_set"]["sha256"], "cases": os.path.abspath(a.cases)})
    for name, e in res["estimators"].items():
        line = "  ".join(f"{d}: peak {v['all']['peak_err_K']['mean_group_median']:.3f} K" for d, v in e["summary"].items())
        print(f"{name:12s} {line}")


if __name__ == "__main__":
    main()
