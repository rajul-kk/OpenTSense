"""F57 dry: the gated path (G110's estimators fitted on G109's g71 train split, then `_score_cva6` on an unseen-design
case set) run on G110's cva6 case set only; every summary number must equal G110's recorded cva6 extension. Also
records cost and the sha256 of F46's g71_ihp case set, which is NOT scored here (its first score is the gated run).

Usage (repo root): python gates/f57/dry/parity.py <out json>
"""
import json
import os
import sys
import time


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

G71, CVA6 = "gates/g109/runs/gated/g71.npz", "gates/g109/runs/amend/cva6.npz"
IHP = "gates/f46/cases/v1/g71_ihp.npz"


def numbers(x, pre=""):
    """{dotted key: float} for every number in a nested summary."""
    if isinstance(x, dict):
        return {k: v for kk, vv in x.items() for k, v in numbers(vv, f"{pre}{kk}.").items()}
    return {pre[:-1]: float(x)} if isinstance(x, (int, float)) and not isinstance(x, bool) else {}


def main(out):
    cs = {p: CaseSet.load(os.path.join(ROOT, p)) for p in (G71, CVA6)}
    for p, c in cs.items():                       # G110's content sha256 (CaseSet.sha256), as its _check_pinned_shas
        if c.sha256() != g110.PINNED_SHAS[p]:
            raise SystemExit(f"{p} is not G110's pinned case set")
    rec = json.load(open(os.path.join(ROOT, "gates/g110/record/gated/result.json")))["extensions"]["cva6"]["estimators"]
    t0 = time.time()
    _, _, _, _, fitted = g110._score_seen(cs[G71], g110.FULL_ESTS, return_fitted=True)
    t1 = time.time()
    meta = g110._score_cva6(cs[CVA6], fitted, g110.FULL_ESTS)[0]
    t2 = time.time()
    diff = {}
    for name, r in rec.items():
        a, b = numbers(r["summary"]), numbers(meta["estimators"].get(name, {}).get("summary", {}))
        keys = set(a) | set(b)
        diff[name] = max((abs(a[k] - b[k]) if k in a and k in b else float("inf")) for k in keys) if keys else None
    res = {"max_abs_diff_vs_g110_cva6": diff, "parity": all(v == 0.0 for v in diff.values() if v is not None),
           "fit_s": round(t1 - t0, 1), "score_cva6_s": round(t2 - t1, 1),
           "g71_ihp_file_sha256": manifest.file_sha256(os.path.join(ROOT, IHP)), "g71_ihp_scored": False}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
