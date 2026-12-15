"""F74 best classical baseline, fixed on the development reference (never on fresh rows): per reference, profile and
primary metric, the classical estimator with the lowest mean over groups of the group median.
Usage (from opentsense/): python gates/f74/dry/best_classical.py <devref.json> <out.json>
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gates.f74 import build
from opentsense import manifest

# protocol.md section 5's ladder: average, regularised inversion by UPRE or discrepancy (both references), the
# learned-prior Bayes family; G77's deliberately wrong-sigma runs and the GCV / L-curve rules are not in it
CLASSICAL = ("average", "ridge_upre", "ridge_dp", "ridge_upre_ref", "ridge_dp_ref", "bayes_power", "bayes_lw",
             "bayes_ref")
REFS = {"unseen-workload": ("g71_test", "g71_workload"), "unseen-hotspot": ("g71_hotspot",)}


def main(devref, out):
    sets = json.loads(Path(devref).read_text())["sets"]
    res = {"classical": list(CLASSICAL), "best": {}}
    for ref, parts in REFS.items():
        for prof in build.PROFILES:
            for k in ("peak_err_K", "pow_rel"):
                score = {}
                for e in CLASSICAL:
                    g = [v for p in parts for v in (sets[f"{p}_{prof}"]["estimators"][e][k] or {}).values()]
                    if g:
                        score[e] = float(np.mean(g))
                best = min(score, key=score.get)
                res["best"][f"{ref}|{prof}|{k}"] = {"estimator": best, "mean_group_median": score[best]}
    manifest.write_json(res, out)
    for key, v in res["best"].items():
        print(key, v["estimator"], round(v["mean_group_median"], 4))


if __name__ == "__main__":
    main(*sys.argv[1:3])
