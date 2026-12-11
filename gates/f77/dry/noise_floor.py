"""F77 noise floor: redraw sensor noise and recompute both bar ratios, arm / linear, on the buried die.

Usage: noise_floor.py <build dir> <split> <n_draws> <arm> [...]
Each draw makes one N(0, noise_K) array and reads every case set with it, so arms and G84's set share their scored
readings as in the gate. Ratios: field_model RMSE and bayes_power power error (mean of per-program medians).
Writes <build dir>/noise_<split>.json.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from gates.f76 import build as f76  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.score import score  # noqa: E402

BARS = {"field_model": "rmse_K", "bayes_power": "pow_rel"}


def read(cs, z):
    """The case set read with the given standard-normal noise array."""
    T = cs.T.reshape(cs.N, -1)[:, cs.flat_sensors]
    return CaseSet(dict(cs.a, readings=(T + z * float(cs.noise_K)).astype(cs.readings.dtype)))


def buried(cs, split):
    """{estimator: mean group-median of its bar metric} on the buried die."""
    s = score(cs, list(BARS), split, n_boot=1)[0]["estimators"]
    die = str(cs.dies[int(np.flatnonzero(cs.buried)[0])])
    return {e: s[e]["summary"][die]["all"][k]["mean_group_median"] for e, k in BARS.items()}


def main(d, split, n, arms):
    lin = CaseSet.load(f76.CASES)
    sets = {a: CaseSet.load(os.path.join(d, f"cases_{a}.npz")) for a in arms}
    out = {"split": split, "n_draws": n, "ratio": {a: {e: [] for e in BARS} for a in arms}}
    for seed in range(n):
        z = np.random.default_rng(seed).standard_normal(lin.readings.shape)
        base = buried(read(lin, z), split)
        for a, cs in sets.items():
            m = buried(read(cs, z), split)
            for e in BARS:
                out["ratio"][a][e].append(m[e] / base[e])
        print(seed, {a: {e: round(v[-1], 4) for e, v in r.items()} for a, r in out["ratio"].items()}, flush=True)
    out["summary"] = {a: {e: {"min": min(v), "max": max(v), "mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1))}
                          for e, v in r.items()} for a, r in out["ratio"].items()}
    with open(os.path.join(d, f"noise_{split}.json"), "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4:])
