"""G110 near-miss controls on cal (train fit). Usage: python gates/g110/dry/controls.py OUT.json"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, BayesRef

SETS = {"g71": ("bot", "top"), "s2": ("base", "d0")}   # primary die, die whose prior it is swapped with


class WrongDie(BayesRef):
    """bayes_ref with the primary die's prior block swapped with another die's (near-miss control)."""

    def __init__(self, a, b):
        self.shrink, self.a, self.b, self.name = 1e-3, a, b, "bayes_ref_wrong_die"

    def fit(self, cs, idx):
        super().fit(cs, idx)
        p = np.arange(len(self.mu)).reshape(len(cs.dies), -1)
        p[[self.a, self.b]] = p[[self.b, self.a]]
        p = p.ravel()
        self.C = self.C[np.ix_(p, p)]
        self.HC = self.H @ self.C
        self.HCH = self.HC @ self.H.T
        return self


def main(out):
    res = {}
    for stack, (die, other) in SETS.items():
        cs = CaseSet.load(ROOT / f"gates/g109/runs/gated/{stack}.npz")
        tr, cal = cs.idx("train"), cs.idx("cal")
        assert "test" not in cs.split[np.r_[tr, cal]]
        dies = list(cs.dies)
        di = dies.index(die)
        ests = {n: REGISTRY[n]() for n in ("field_model", "bayes_ref", "ridge_map", "ridge_map_a10000")}
        ests["bayes_ref_wrong_die"] = WrongDie(di, dies.index(other))
        per = {}
        for n, e in ests.items():
            p = e.fit(cs, tr).predict(cs.public(cal))
            per[n] = metrics.per_case(cs.T[cal], p["T"], float(cs.cell_um), cs.P[cal], p.get("P"))
        g = cs.group[cal]
        pairs = [("ridge_map_a10000", "field_model", "peak_err_K"), ("ridge_map_a10000", "ridge_map", "peak_err_K"),
                 ("bayes_ref_wrong_die", "bayes_ref", "pow_rel"), ("bayes_ref_wrong_die", "bayes_ref", "peak_err_K")]
        res[stack] = {"die": die, "case_set_sha256": cs.sha256(),
                      "score": {n: {k: metrics.summary(m[k][:, di], g) for k in ("peak_err_K", "pow_rel")}
                                for n, m in per.items()},
                      "control_minus_reference": {f"{a} - {b} ({k})": metrics.bootstrap_diff(
                          per[a][k][:, di], per[b][k][:, di], g) for a, b, k in pairs}}
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in
                            ("gates/g110/dry/controls.py", "opentsense/bench/learned.py",
                             "gates/g109/runs/gated/g71.npz", "gates/g109/runs/gated/s2.npz")}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)
    for st in SETS:
        for c, d in res[st]["control_minus_reference"].items():
            print(f"{st:4s} {c:48s} diff {d['diff']:+.4f}  ci95 [{d['ci95'][0]:+.4f}, {d['ci95'][1]:+.4f}]")


if __name__ == "__main__":
    main(sys.argv[1])
