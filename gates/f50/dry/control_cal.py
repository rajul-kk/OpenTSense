"""F50/F52 dry control before registration: do the rebuilt ungated case sets score like G109's own, on the cal split?

The gated runs compare their ungated/TT test scores with G110's record (tolerance 1e-6). The rebuild differs from
G109's sets by up to 5e-14 K, so this checks on cal (never test) that the difference cannot move a score (e.g. flip
ridge_map's CV-chosen alpha). Usage: python gates/f50/dry/control_cal.py <out.json>
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.g110 import run as g110
from opentsense.bench.cases import CaseSet

NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
STACKS = {"g71": "bot", "s2": "base"}


def main(out):
    res = {}
    for stack, die in STACKS.items():
        a = g110._score_seen(CaseSet.load(ROOT / f"gates/f50/dry/est-v1/{stack}_ungated.npz"), NAMES, split="cal")[0]
        b = g110._score_seen(CaseSet.load(ROOT / f"gates/g109/runs/gated/{stack}.npz"), NAMES, split="cal")[0]
        for n in NAMES:
            for m in ("peak_err_K", "pow_rel"):
                va, vb = (x["estimators"][n]["summary"][die]["all"][m] for x in (a, b))
                va, vb = (None if v is None else v["mean_group_median"] for v in (va, vb))
                res[f"{stack}/{n}/{m}"] = {"rebuilt": va, "g109": vb,
                                           "abs_diff": None if va is None else abs(va - vb)}
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("max abs diff", max(v["abs_diff"] for v in res.values() if v["abs_diff"] is not None))


if __name__ == "__main__":
    main(sys.argv[1])
