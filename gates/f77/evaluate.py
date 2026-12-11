"""F77 verdict from the test scores: validity checks first, then the owner's bar.

Usage: evaluate.py <test dir>
Reads <test dir>/score_test.json and cases_def_{shape,full}.npz; writes <test dir>/result.json.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from gates.f76 import build as f76  # noqa: E402
from gates.f76.evaluate import G84_REL_TOL, linear_check  # noqa: E402
from gates.f77 import build  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

ARMS = ("def_shape", "def_full")
BAR_FIELD, BAR_POWER = 2.0, 1.10


def main(d):
    sc = json.load(open(os.path.join(d, "score_test.json")))
    lin = CaseSet.load(f76.CASES)
    tr = lin.split == "train"
    rows = {}
    for a in ARMS:
        cs = CaseSet.load(os.path.join(d, f"cases_{a}.npz"))
        rows[a] = {"nontrain_equal": all(np.array_equal(cs.a[k][~tr], lin.a[k][~tr]) for k in ("T", "readings", "P")),
                   "train_differs": all(not np.array_equal(cs.a[k][tr], lin.a[k][tr]) for k in ("T", "readings", "P"))}
    par = sc["parity_g84"]
    g84_worst = linear_check(sc["linear"])
    valid = {"plumb_max_K": {a: sc["arms"][a]["plumb_max_K"] for a in ARMS},
             "plumb_ok": all(sc["arms"][a]["plumb_max_K"] <= build.PLUMB_TOL_K for a in ARMS),
             "parity_g84": par,
             "parity_ok": par["field_max_K"] <= build.PARITY_TOL_K and par["bin_W_rel"] <= build.PARITY_TOL_REL,
             "cases": rows, "cases_ok": all(all(r.values()) for r in rows.values()),
             "linear_vs_g84_worst_rel": g84_worst, "linear_matches_g84": g84_worst <= G84_REL_TOL}
    s, li = sc["arms"]["def_shape"]["score"], sc["linear"]
    ratio = {"field_model_rmse": s["field_model"]["bot"]["rmse_K"] / li["field_model"]["bot"]["rmse_K"],
             "bayes_power_err": s["bayes_power"]["bot"]["pow_rel"] / li["bayes_power"]["bot"]["pow_rel"]}
    full = sc["arms"]["def_full"]["score"]
    ok = valid["plumb_ok"] and valid["parity_ok"] and valid["cases_ok"] and valid["linear_matches_g84"]
    bar = {"field_ge_2.0": ratio["field_model_rmse"] >= BAR_FIELD, "power_ge_1.10": ratio["bayes_power_err"] >= BAR_POWER}
    verdict = "INVALID" if not ok else "PASS" if all(bar.values()) else "FAIL"
    out = {"gate": "F77", "validity": valid, "ratio_def_shape_over_linear": ratio, "bar": bar,
           "def_full_descriptive": {"field_model_rmse": full["field_model"]["bot"]["rmse_K"] / li["field_model"]["bot"]["rmse_K"],
                                    "bayes_power_err": full["bayes_power"]["bot"]["pow_rel"] / li["bayes_power"]["bot"]["pow_rel"]},
           "verdict": verdict}
    with open(os.path.join(d, "result.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
