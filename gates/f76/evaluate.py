"""F76 verdict from the test scores: validity checks first, then the owner's bar.

Usage: evaluate.py <test dir> <loop.json>
Reads <test dir>/score_test.json and cases_f{50,75,90}.npz; writes <test dir>/result.json.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f76 import build, score_arms  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

ARMS = ("f50", "f75", "f90")
BAR_F90 = 1.25
G84_RESULT = os.path.join(ROOT, "gates/g84/record/result.json")
G84_REL_TOL = 1e-4          # host vs container float rounding on G84's own test scores


def linear_check(lin):
    """Worst relative difference of the linear arm's test means from G84's recorded test means."""
    rec = json.load(open(G84_RESULT))["reported"]
    worst = 0.0
    for e, dies in lin.items():
        for d, ms in dies.items():
            for k, v in ms.items():
                want = rec[e][d][k]["mean_group_median"]
                worst = max(worst, abs(v - want) / abs(want))
    return worst


def main(d, loop_path):
    sc = json.load(open(os.path.join(d, "score_test.json")))
    loop = json.load(open(loop_path))["arms"]
    lin = CaseSet.load(build.CASES)
    tr = lin.split == "train"
    nontrain_equal = all(
        all(np.array_equal(h.a[k][~tr], fb.a[k][~tr]) for k in ("T", "readings", "P"))
        for fb in (CaseSet.load(os.path.join(d, f"cases_{a}.npz")) for a in ARMS)
        for h in [score_arms.hybrid(lin, fb)])
    g84_worst = linear_check(sc["linear"])
    valid = {"converged": all(loop[a]["iterations_max"] < build.MAX_IT for a in ARMS),
             "nontrain_equal": nontrain_equal,
             "linear_vs_g84_worst_rel": g84_worst, "linear_matches_g84": g84_worst <= G84_REL_TOL}
    ratio = {a: sc["arms"][a]["mismatch"]["field_model"]["bot"]["rmse_K"]
             / sc["arms"][a]["matched"]["field_model"]["bot"]["rmse_K"] for a in ARMS}
    ok = valid["converged"] and valid["nontrain_equal"] and valid["linear_matches_g84"]
    bar = {"f90_ge_1.25": ratio["f90"] >= BAR_F90, "rises": ratio["f50"] < ratio["f75"] < ratio["f90"]}
    verdict = "INVALID" if not ok else "PASS" if all(bar.values()) else "FAIL"
    out = {"gate": "F76", "validity": valid, "ratio_mismatch_over_matched": ratio, "bar": bar, "verdict": verdict}
    with open(os.path.join(d, "result.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
