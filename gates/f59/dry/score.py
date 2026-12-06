"""F59 dry: G110's estimators on the BSPDN v2 case sets (test split) next to G110's frontside record, and G107's
budget on the BSPDN v1 case set (dry chips 1-5) next to G107's dry budget.

Usage (repo root): python gates/f59/dry/score.py <cases dir> <out dir>
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.g107.dry import budget  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
METRICS = ("peak_err_K", "rmse_K", "pow_rel")


def value(meta, name, die, metric):
    v = meta["estimators"][name]["summary"][die]["all"].get(metric)
    return None if v is None else v["mean_group_median"]


def main(cases, out):
    os.makedirs(out, exist_ok=True)
    rec = json.load(open(os.path.join(ROOT, "gates/g110/record/gated/result.json")))["primary"]
    res = {}
    for stack in ("g71", "s2"):
        t0 = time.time()
        meta, _, _, _ = g110._score_seen(CaseSet.load(os.path.join(cases, f"v2-{stack}.npz")), NAMES)
        die = g110.PRIMARY_DIE[stack]
        res[stack] = {"die": die, "score_s": round(time.time() - t0, 1),
                      "bspdn": {n: {m: value(meta, n, die, m) for m in METRICS} for n in NAMES},
                      "frontside_g110": {n: {m: value(rec[f"{stack}_ideal"], n, die, m) for m in METRICS} for n in NAMES}}
        print(stack, json.dumps(res[stack]), flush=True)
    json.dump(res, open(os.path.join(out, "g110_bspdn.json"), "w"), indent=1)
    budget.main(os.path.join(cases, "v1-g71.npz"), os.path.join(out, "g107_bspdn.json"))


if __name__ == "__main__":
    main(*sys.argv[1:3])
