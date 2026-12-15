"""F74 bar power at no true gap (D9): per reference, profile, estimator and metric, the between-group SD of the
reference groups, the SE of an 8-fresh vs reference mean gap, and the chance the bar passes when the gap is 0
(non-central t on the pooled SD, df = n_fresh + n_ref - 2).
Usage (from opentsense/): python gates/f74/dry/power.py <devref.json> <aa.json> <out.json>
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import nct, t

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from opentsense import manifest

N_FRESH = 8
REFS = {"unseen-workload": ("g71_test", "g71_workload"), "unseen-hotspot": ("g71_hotspot",)}


def main(devref, aa, out):
    ref = json.loads(Path(devref).read_text())["sets"]
    margin = {(r["profile"], r["estimator"], r["metric"]): r["margin"] for r in json.loads(Path(aa).read_text())["rows"]}
    res = {"n_fresh": N_FRESH, "rows": [], "summary": {}}
    for name, parts in REFS.items():
        for (prof, e, k), m in sorted(margin.items()):
            g = [v for p in parts for v in ref[f"{p}_{prof}"]["estimators"][e][k].values()]
            df = N_FRESH + len(g) - 2
            se = float(np.std(g, ddof=1) * np.sqrt(1 / N_FRESH + 1 / len(g)))
            p = float(nct.cdf(-t.ppf(0.95, df), df, -m / se)) if se > 0 else 1.0
            res["rows"].append({"reference": name, "profile": prof, "estimator": e, "metric": k, "se": se,
                                "margin": m, "p_pass_at_zero": p})
        for k in ("peak_err_K", "pow_rel"):
            rs = [r for r in res["rows"] if r["reference"] == name and r["metric"] == k]
            p = np.array([r["p_pass_at_zero"] for r in rs])
            res["summary"][f"{name}|{k}"] = {"cells": len(rs), "median_p_pass": float(np.median(p)),
                                             "share_below_0.8": float(np.mean(p < 0.8))}
    manifest.write_json(res, out)
    for key, v in res["summary"].items():
        print(key, {a: round(b, 3) for a, b in v.items()})


if __name__ == "__main__":
    main(*sys.argv[1:4])
