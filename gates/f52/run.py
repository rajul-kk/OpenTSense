"""F52 gated run: G110's estimators trained and calibrated at TT, scored once on test chips at the SS or FF corner.

A corner is a uniform scale on the Ibex die's power (F52 dry step 1: region cosine to TT 0.99999). Each variant
scales the test programs' dyn_W only, so G84's train-median normaliser and every train/cal case stay at TT and the
test cases' CPU block draws k x its TT watts. The TPU maps, the dark background and S2's other tiers stay at TT.
Variants: FF x 1.304 and SS x 0.789 at the TT clock, SS x 0.537 at the slowed clock
(0.7892 x 1,400 / 2,058.2 ps: the SS period that closes the -658.2 ps worst path).
Usage: python gates/f52/run.py <out dir>
"""
import copy
import dataclasses
import json
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
import make_cases

from gates.g110 import run as g110
from opentsense import manifest
from opentsense.bench.cases import CaseSet

TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
G110_RECORD = ROOT / "gates/g110/record/gated/result.json"
STACKS = {"g71": "bot", "s2": "base"}
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
GATED_ESTS = ("ridge_map", "field_model")
VARIANTS = {"TT": 1.0, "FF": 1.304, "SS": 0.789, "SS_slow": 0.537}   # from dry/summary-v1.json and dry/slack-v1
BAR_RATIO = 1.5                                 # registered: corner peak error <= 1.5 x TT peak error
CONTROL_TOL = 1e-6
PINNED = {                                      # registration section 2 (A2)
    "gates/g81b/runs/g109-ibex-tt/result.json": "4f1978cb6de4679441b7ff2a03735a7cd0a3289620a19d0c7d2e267aee12949c",
    "gates/g110/record/gated/result.json": "b88d5c6266ebd61a01f310d2c3d259c5128e6e2c8742024e46bece07df836f83",
}


def check_pinned():
    bad = [p for p, h in PINNED.items() if manifest.file_sha256(ROOT / p) != h]
    if bad:
        raise ValueError(f"inputs differ from the registration: {bad}")


def ready(path):
    """A file written with its JSON sidecar last (make_cases, G110 units) is complete only when both exist."""
    return path.exists() and path.with_suffix(".json").exists()


def result_copy(k, out):
    """G109's TT result.json with every test program's dyn_W mean scaled by k."""
    res = json.loads((TT / "result.json").read_text(encoding="utf-8"))
    by = json.loads((ROOT / "gates/g84/dry/cases.json").read_text(encoding="utf-8"))["programs_by_split"]
    new = copy.deepcopy(res)
    for p in by["test"]:
        new["programs"][p]["dyn_W"]["mean"] = res["programs"][p]["dyn_W"]["mean"] * k
    out.write_text(json.dumps(new, indent=1), encoding="utf-8")
    return out


def summary_value(meta, name, die, metric):
    v = meta["estimators"][name]["summary"][die]["all"][metric]
    return None if v is None else v["mean_group_median"]


def same_train_cal(a, b):
    idx = np.concatenate([a.idx("train"), a.idx("cal")])
    return bool(np.array_equal(np.asarray(a.T)[idx], np.asarray(b.T)[idx])
                and np.array_equal(np.asarray(a.P)[idx], np.asarray(b.P)[idx]))


def build_and_score(out, stack, v, res):
    """One unit: build (or reuse) the variant's case set, then score (or reuse) G110's estimators on its test split."""
    npz = out / f"{stack}_{v}.npz"
    if not ready(npz):
        make_cases.main(str(npz), dataclasses.replace(make_cases.spec_v2(str(TT), stack), cpu_result_path=str(res)))
    unit = out / "units" / f"{stack}_{v}.npz"
    if ready(unit):
        return g110._load_unit(unit, NAMES)["meta"]
    t0 = time.time()
    meta, per, groups, dies = g110._score_seen(CaseSet.load(npz), NAMES)
    meta["score_s"] = round(time.time() - t0, 1)
    unit.parent.mkdir(exist_ok=True)
    g110._save_unit(unit, per, groups, dies, meta)
    return meta


def control(units, g110_rec):
    """({check: values}, all match): the TT variant's test scores vs G110's record, within CONTROL_TOL."""
    out, ok = {}, True
    for stack, die in STACKS.items():
        for n in NAMES:
            for metric in ("peak_err_K", "pow_rel"):
                a = summary_value(units[f"{stack}_TT"], n, die, metric)
                b = summary_value(g110_rec[f"{stack}_ideal"], n, die, metric)
                same = (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= CONTROL_TOL)
                ok &= same
                out[f"{stack}/{n}/{metric}"] = {"f52": a, "g110": b, "match": same}
    return out, ok


def table_and_bar(units):
    """({stack/estimator/variant: errors}, {registered check: met}); a missing error counts as not met."""
    table, bar = {}, {}
    for stack, die in STACKS.items():
        for n in NAMES:
            for v in VARIANTS:
                table[f"{stack}/{n}/{v}"] = {m: summary_value(units[f"{stack}_{v}"], n, die, m)
                                             for m in ("peak_err_K", "pow_rel")}
            if n in GATED_ESTS:
                tt = table[f"{stack}/{n}/TT"]["peak_err_K"]
                for v in VARIANTS:
                    if v != "TT":
                        e = table[f"{stack}/{n}/{v}"]["peak_err_K"]
                        bar[f"{stack}/{n}/{v}"] = (e is not None and tt is not None and np.isfinite(e)
                                                   and bool(e <= BAR_RATIO * tt))
    return table, bar


def main(out_dir):
    t_start = time.time()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    check_pinned()
    g110_rec = json.loads(G110_RECORD.read_text(encoding="utf-8"))["primary"]
    result = {"gate": "F52", "variants": VARIANTS, "units": {}, "train_cal_identical": {}}
    for v, k in VARIANTS.items():
        res = result_copy(k, out / f"result_{v}.json")
        for stack in STACKS:
            result["units"][f"{stack}_{v}"] = build_and_score(out, stack, v, res)
            if v != "TT":
                result["train_cal_identical"][f"{stack}_{v}"] = same_train_cal(
                    CaseSet.load(out / f"{stack}_{v}.npz"), CaseSet.load(out / f"{stack}_TT.npz"))
            print(stack, v, "scored", flush=True)
    result["control"], ok = control(result["units"], g110_rec)
    ok &= all(result["train_cal_identical"].values())
    result["control_pass"] = ok
    table, bar = table_and_bar(result["units"])
    result["table"], result["bar"] = table, bar
    result["verdict"] = "FAIL" if not ok else ("PASS" if all(bar.values()) else "FAIL")
    result["wall_s"] = round(time.time() - t_start, 1)
    result["peak_rss_GB"] = round(psutil.Process().memory_info().peak_wset / 2**30, 3)
    g110._write_json_atomic(g110._sanitise_json(result), out / "result.json")
    manifest.write(str(out / "manifest.json"), {"script": "gates/f52/run.py", "variants": VARIANTS,
                                               "estimators": list(NAMES)})
    print("verdict", result["verdict"], "control", ok, json.dumps(bar))


if __name__ == "__main__":
    main(sys.argv[1])
