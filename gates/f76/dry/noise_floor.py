"""F76 noise floor: redraw sensor noise and recompute the bar's ratio, buried field_model RMSE mismatch / matched.

Usage: noise_floor.py <build dir> <split> <n_draws> <label> [...]
Each draw gives every case set fresh N(0, noise_K) readings from one seed. The "null" arm uses G84's linear set as
the loop's set, so its ratio shows the spread from noise alone. Writes <build dir>/noise_<split>.json.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from gates.f76 import build, score_arms  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.score import score  # noqa: E402

NAME = "field_model"


def redraw(cs, rng):
    """The case set with fresh sensor noise."""
    T = cs.T.reshape(cs.N, -1)[:, cs.flat_sensors]
    return CaseSet(dict(cs.a, readings=(T + rng.normal(0, float(cs.noise_K), T.shape)).astype(cs.readings.dtype)))


def rmse(cs, split):
    """Mean group-median buried-die RMSE of the field model."""
    s = score(cs, [NAME], split, n_boot=1)[0]["estimators"][NAME]["summary"]
    die = str(cs.dies[int(np.flatnonzero(cs.buried)[0])])
    return s[die]["all"]["rmse_K"]["mean_group_median"]


def main(d, split, n, labels):
    lin = CaseSet.load(build.CASES)
    sets = {"null": lin, **{lab: CaseSet.load(os.path.join(d, f"cases_{lab}.npz")) for lab in labels}}
    out = {"split": split, "n_draws": n, "ratio": {k: [] for k in sets}}
    for seed in range(n):
        rng = np.random.default_rng(seed)
        ln = redraw(lin, rng)
        for k, fb in sets.items():
            fbn = redraw(fb, rng)
            out["ratio"][k].append(rmse(score_arms.hybrid(ln, fbn), split) / rmse(fbn, split))
        print(seed, {k: round(v[-1], 4) for k, v in out["ratio"].items()}, flush=True)
    out["summary"] = {k: {"min": min(v), "max": max(v), "mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1))}
                      for k, v in out["ratio"].items()}
    with open(os.path.join(d, f"noise_{split}.json"), "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4:])
