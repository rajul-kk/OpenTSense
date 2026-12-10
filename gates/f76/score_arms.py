"""Score F76 arms: estimators fitted on G84's linear train cases (mismatch) or on the loop's train cases (matched).

Usage: score_arms.py <build dir> <split> <label> [...]
Writes <build dir>/score_<split>.json: per arm and die, mean group-median peak error, RMSE and power error.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from gates.f76 import build  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.score import means, score  # noqa: E402

NAMES = ["average", "field_model", "bayes_power"]


def hybrid(lin, fb):
    """Train cases from the linear set, every other case from the loop's set."""
    tr = lin.split == "train"
    a = dict(fb.a)
    for k in ("T", "readings", "P"):
        a[k] = np.where(tr.reshape((-1,) + (1,) * (fb.a[k].ndim - 1)), lin.a[k], fb.a[k])
    return CaseSet(a)


def main(d, split, labels):
    lin = CaseSet.load(build.CASES)
    out = {"split": split, "linear": means(score(lin, NAMES, split, n_boot=1)[0]), "arms": {}}
    for lab in labels:
        fb = CaseSet.load(os.path.join(d, f"cases_{lab}.npz"))
        out["arms"][lab] = {"matched": means(score(fb, NAMES, split, n_boot=1)[0]),
                            "mismatch": means(score(hybrid(lin, fb), NAMES, split, n_boot=1)[0])}
        print(lab, json.dumps(out["arms"][lab]["mismatch"]["field_model"]), flush=True)
    with open(os.path.join(d, f"score_{split}.json"), "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
