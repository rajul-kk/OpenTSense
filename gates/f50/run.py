"""F50 gated run: G110's frozen estimators on clock-gated vs ungated case sets, scored once on the test programs.

Inputs: the dry run's per-window gating rows for train/cal (`dry/gating-v2.jsonl`) and the gated run's rows for the
test programs (`gating.py --gated`). Per arm, each program's dyn_W is scaled by its gated/ungated power ratio and the
g71 and S2 case sets are rebuilt through G84's `make_cases.main` (same split, stacks and sensors as G109/G110).
Arms: `flop`, `tree` keep G84's CPU budget (the train-median program draws the same watts: wider relative spread);
`flop_budget`, `tree_budget` also scale the budget by the train median's gated/ungated level (a chip drawing less).
Estimators fit on train and score test exactly as G110 (`gates/g110/run.py` `_score_seen`), group bootstrap as G110.
Usage: python gates/f50/run.py <dry gating.jsonl> <test gating.jsonl> <out dir>
"""
import dataclasses
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
sys.path.insert(0, str(ROOT / "gates/f50/dry"))
import estimators as dry  # F50 dry: arm_ratios, result_copy
import make_cases

from gates.g110 import run as g110
from opentsense import manifest
from opentsense.bench.cases import CaseSet

TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
G110_RECORD = ROOT / "gates/g110/record/gated/result.json"
STACKS = {"g71": "bot", "s2": "base"}
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
GATED_ESTS = ("ridge_map", "field_model")
ARMS = {"ungated": (None, False), "flop": ("flop", False), "tree": ("tree", False),
        "flop_budget": ("flop", True), "tree_budget": ("tree", True)}
PINNED = {                                      # registration section 2 (A2)
    "gates/f50/dry/gating-v2.jsonl": "da8a5a8bdac4f5ae11081789c0dddf4b6643d23ffd068ac39617b0499bf07bd2",
    "gates/g81b/runs/g109-ibex-tt/result.json": "4f1978cb6de4679441b7ff2a03735a7cd0a3289620a19d0c7d2e267aee12949c",
    "gates/g110/record/gated/result.json": "b88d5c6266ebd61a01f310d2c3d259c5128e6e2c8742024e46bece07df836f83",
}
BAR_ARM = "tree"
BAR_K = 0.03                                    # registered: tree - ungated peak error <= +0.03 K
CONTROL_TOL = 1e-6                              # ungated test scores vs G110's record


def load_rows(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def split_of():
    by = json.loads((ROOT / "gates/g84/dry/cases.json").read_text(encoding="utf-8"))["programs_by_split"]
    return {p: s for s, ps in by.items() for p in ps}


def check_pinned():
    bad = [p for p, h in PINNED.items() if manifest.file_sha256(ROOT / p) != h]
    if bad:
        raise ValueError(f"inputs differ from the registration: {bad}")


def check_complete(rows, progs):
    """Every program in `progs` has one row per kept VCD window, and nothing else is present."""
    have = Counter(r["program"] for r in rows)
    want = {p: len(list((TT / p).glob("w*.vcd"))) for p in progs}
    if dict(have) != want:
        raise ValueError(f"window rows incomplete or extra: have {dict(have)}, want {want}")


def ready(path):
    """A file written with its JSON sidecar last (make_cases, G110 units) is complete only when both exist."""
    return path.exists() and path.with_suffix(".json").exists()


def budget_scale(ratio, split):
    """median over train of gated dyn_W / median over train of ungated dyn_W (G84's normaliser)."""
    res = json.loads((TT / "result.json").read_text(encoding="utf-8"))["programs"]
    tr = [p for p, s in split.items() if s == "train"]
    return float(np.median([res[p]["dyn_W"]["mean"] * ratio[p] for p in tr]) / np.median([res[p]["dyn_W"]["mean"] for p in tr]))


def summary_value(meta, name, die, metric):
    v = meta["estimators"][name]["summary"][die]["all"][metric]
    return None if v is None else v["mean_group_median"]


def build_and_score(out, stack, arm, res, k):
    """One unit: build (or reuse) the arm's case set, then score (or reuse) G110's estimators on its test split."""
    npz = out / f"{stack}_{arm}.npz"
    if not ready(npz):
        make_cases.main(str(npz), dataclasses.replace(make_cases.spec_v2(str(TT), stack), cpu_result_path=str(res),
                                                      cpu_scale=k))
    unit = out / "units" / f"{stack}_{arm}.npz"
    if ready(unit):
        return g110._load_unit(unit, NAMES)
    t0 = time.time()
    meta, per, groups, dies = g110._score_seen(CaseSet.load(npz), NAMES)
    meta["score_s"] = round(time.time() - t0, 1)
    unit.parent.mkdir(exist_ok=True)
    g110._save_unit(unit, per, groups, dies, meta)
    return {"meta": meta, "per": per, "groups": groups, "dies": dies}


def control(units, g110_rec):
    """({check: values}, all match): the ungated arm's test scores vs G110's record, within CONTROL_TOL."""
    out, ok = {}, True
    for stack, die in STACKS.items():
        meta, rec = units[f"{stack}_ungated"]["meta"], g110_rec[f"{stack}_ideal"]
        for n in NAMES:
            for metric in ("peak_err_K", "pow_rel"):
                a, b = summary_value(meta, n, die, metric), summary_value(rec, n, die, metric)
                same = (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= CONTROL_TOL)
                ok &= same
                out[f"{stack}/{n}/{metric}"] = {"f50": a, "g110": b, "match": same}
    return out, ok


def contrasts(units):
    """{stack/arm/estimator/metric: G110 group bootstrap of arm - ungated} on the primary die, paired by group."""
    out = {}
    for stack, die in STACKS.items():
        base = units[f"{stack}_ungated"]
        di = base["dies"].index(die)
        for arm in ARMS:
            if arm == "ungated":
                continue
            u = units[f"{stack}_{arm}"]
            for n in NAMES:
                for metric in ("peak_err_K", "pow_rel"):
                    if metric not in u["per"][n]:
                        continue                    # field_model has no power output
                    a, b = u["per"][n][metric][:, di], base["per"][n][metric][:, di]
                    key = f"{stack}/{arm}/{n}/{metric}"
                    if not (np.isfinite(a).all() and np.isfinite(b).all()):
                        out[key] = {"diff": None, "non_finite": True}
                        continue
                    ga, gb = g110.group_medians(a, u["groups"]), g110.group_medians(b, base["groups"])
                    out[key] = g110.bootstrap_from_group_medians(ga, gb)
    return out


def bar_checks(con):
    """The registered bar per stack and gated estimator; a missing or non-finite contrast counts as not met."""
    bar = {}
    for s in STACKS:
        for n in GATED_ESTS:
            d = con.get(f"{s}/{BAR_ARM}/{n}/peak_err_K", {}).get("diff")
            bar[f"{s}/{n}"] = d is not None and d <= BAR_K
    return bar


def main(dry_jsonl, test_jsonl, out_dir):
    t_start = time.time()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    check_pinned()
    split = split_of()
    dry_rows, test_rows = load_rows(dry_jsonl), load_rows(test_jsonl)
    check_complete(dry_rows, [p for p, s in split.items() if s != "test"])
    check_complete(test_rows, [p for p, s in split.items() if s == "test"])
    ratios = dry.arm_ratios(dry_rows + test_rows)
    if set(ratios["tree"]) != set(split):
        raise ValueError("every program needs a gating ratio")
    g110_rec = json.loads(G110_RECORD.read_text(encoding="utf-8"))["primary"]
    result = {"gate": "F50", "ratios": ratios, "budget_scale": {}, "units": {}}
    for arm, (src, scaled) in ARMS.items():
        k = budget_scale(ratios[src], split) if scaled else 1.0
        result["budget_scale"][arm] = k
        res = dry.result_copy(ratios[src] if src else {}, out / f"result_{arm}.json")
        for stack in STACKS:
            result["units"][f"{stack}_{arm}"] = build_and_score(out, stack, arm, res, k)
            print(stack, arm, "scored", flush=True)
    result["control"], ok = control(result["units"], g110_rec)
    result["control_pass"] = ok
    result["contrasts"] = contrasts(result["units"])
    bar = bar_checks(result["contrasts"])
    result["bar"] = bar
    result["verdict"] = "FAIL" if not ok else ("PASS" if all(bar.values()) else "FAIL")
    result["wall_s"] = round(time.time() - t_start, 1)
    result["peak_rss_GB"] = round(psutil.Process().memory_info().peak_wset / 2**30, 3)
    for u in result["units"].values():
        del u["per"]
        u["groups"] = [str(g) for g in u["groups"]]
    g110._write_json_atomic(g110._sanitise_json(result), out / "result.json")
    manifest.write(str(out / "manifest.json"), {"script": "gates/f50/run.py", "dry_jsonl": str(dry_jsonl),
                                               "test_jsonl": str(test_jsonl), "estimators": list(NAMES)})
    print("verdict", result["verdict"], "control", ok, json.dumps(bar))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
