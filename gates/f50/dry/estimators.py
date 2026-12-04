"""F50 dry, step 3: do G110's estimators lose accuracy when the CPU die's power levels are gated?

G109's CPU block power per program is cpu_budget x dyn_W(program) / median over train (G84 `make_cases.py`), so
gating enters through dyn_W. For each arm (ungated, flop, tree) this script:
1. writes a copy of G109's TT result.json with each train/cal program's dyn_W mean scaled by that arm's gated/ungated
   power ratio from `gating-v2.jsonl` (test programs keep G109's values: nothing new is read about them);
2. builds the g71 and S2 case sets through G84's own `make_cases.main` (spec v2, same pinned split, stacks, sensors);
   the ungated arm must reproduce G109's gated case sets byte for byte (control, A15);
3. runs G110's within-train grouped 5-fold CV (`gates/g110/dry/floor.py` `oof`, seeds 0-2) and reports each
   estimator's mean-over-programs error on the primary (buried) die, per arm, with the seed-to-seed SD as the floor.
Never scores cal or test. Usage: python gates/f50/dry/estimators.py <gating-v2.jsonl> <out dir>
"""
import copy
import dataclasses
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
sys.path.insert(0, str(ROOT / "gates/g110/dry"))
import floor  # G110's dry CV, unchanged
import make_cases  # G84/G109's builder, unchanged

from opentsense import manifest
from opentsense.bench.cases import CaseSet

TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
G109 = ROOT / "gates/g109/runs/gated"
ARMS = ("ungated", "flop", "tree")
STACKS = {"g71": "bot", "s2": "base"}
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
SEEDS = (0, 1, 2)


def arm_ratios(rows):
    """{arm: {program: mean gated power / mean ungated power}}."""
    by = defaultdict(list)
    for r in rows:
        by[r["program"]].append(r)
    return {a: {p: float(np.mean([r[f"{a}_W"] for r in rs]) / np.mean([r["ungated_W"] for r in rs]))
                for p, rs in by.items()} for a in ARMS}


def result_copy(ratio, out):
    res = json.loads((TT / "result.json").read_text(encoding="utf-8"))
    new = copy.deepcopy(res)
    for p, k in ratio.items():
        new["programs"][p]["dyn_W"]["mean"] = res["programs"][p]["dyn_W"]["mean"] * k
    out.write_text(json.dumps(new, indent=1), encoding="utf-8")
    return out


def errors(cs, die):
    """{estimator: {metric: [mean over train programs, per seed]}} from out-of-fold predictions."""
    tr = cs.idx("train")
    di = list(cs.dies).index(die)
    out = {n: {k: [] for k in floor.KEYS} for n in NAMES}
    for seed in SEEDS:
        per, _ = floor.oof(cs, NAMES, seed)
        for n in NAMES:
            for k in floor.KEYS:
                g = floor.group_means(per[n][k][:, di], cs.group[tr])
                out[n][k].append(float(np.mean(list(g.values()))))
    return out


def main(jsonl, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(x) for x in Path(jsonl).read_text(encoding="utf-8").splitlines() if x.strip()]
    ratios = arm_ratios(rows)
    summary = {"ratios": ratios, "arms": {}}
    for arm in ARMS:
        res = result_copy(ratios[arm] if arm != "ungated" else {}, out_dir / f"result_{arm}.json")
        summary["arms"][arm] = {}
        for stack, die in STACKS.items():
            npz = out_dir / f"{stack}_{arm}.npz"
            if not npz.exists():
                t0 = time.time()
                spec = dataclasses.replace(make_cases.spec_v2(str(TT), stack), cpu_result_path=str(res))
                make_cases.main(str(npz), spec)
                print(stack, arm, "built", round(time.time() - t0), "s", flush=True)
            cs = CaseSet.load(npz)
            row = {"case_set_sha256": cs.sha256()}
            if arm == "ungated":
                row["reproduces_g109"] = cs.sha256() == CaseSet.load(G109 / f"{stack}.npz").sha256()
            t0 = time.time()
            row["errors"] = errors(cs, die)
            row["cv_s"] = round(time.time() - t0)
            summary["arms"][arm][stack] = row
            print(stack, arm, "cv", row["cv_s"], "s", flush=True)
            (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    manifest.write(str(out_dir / "manifest.json"), {"script": "gates/f50/dry/estimators.py", "jsonl": str(jsonl),
                                                   "seeds": list(SEEDS), "estimators": list(NAMES)})
    print("wrote", out_dir / "summary.json")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
