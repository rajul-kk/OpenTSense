"""F50 part (b) dry, step 5b: G110's estimators on the real clock-gated power levels (train/cal only, never scored).

Same pipeline as part (a)'s `gates/f50/dry/estimators.py`, imported unchanged, with one more arm, `real`: each
train/cal program's dyn_W in G109's TT result.json is scaled by mean(real gated W) / mean(ungated W) over its windows
(from compare_levels.py's per-window rows); test programs keep G109's values. Then g71 and S2 case sets through G84's
`make_cases.main` and G110's within-train grouped 5-fold CV, seeds 0-2, primary die.
Controls (before any build): the levels file names the traincal run and part (a)'s gating-v2.jsonl; its window rows
are part (a)'s windows one for one with part (a)'s exact emulated W; and they reproduce part (a)'s flop and tree ratios
from `est-v1/summary.json` (to 1e-12). CV is reused only when the case set, die, seeds, estimators and the CV code
(part (a)'s script, G110's floor.py, every module of the opentsense package) all hash the same.
Arms: `real` (G84's CPU budget) and `real_budget` (budget scaled by the train-median real level, as part (a)'s run.py).
Usage: python gates/f50/real/estimators.py <levels.json> <out dir>
"""
import dataclasses
import hashlib
import importlib.util
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gates/f50/dry"))   # part (a) imports floor and make_cases from its own dir
_spec = importlib.util.spec_from_file_location("f50_part_a_estimators", ROOT / "gates/f50/dry/estimators.py")
part_a = importlib.util.module_from_spec(_spec)   # by path: this file has the same name (L101)
_spec.loader.exec_module(part_a)

from opentsense import manifest
from opentsense.bench.cases import CaseSet

PART_A_SUMMARY = ROOT / "gates/f50/dry/est-v1/summary.json"
SPLIT = ROOT / "gates/g84/dry/cases.json"
PART_A = ROOT / "gates/f50/dry/gating-v2.jsonl"   # part (a)'s per-window emulated levels
ARMS = ("ungated", "flop", "tree")
RUN = "traincal"   # the train/cal capture compare_levels.py read (gates/f50/real/runs/traincal)


def ratios(windows, arm):
    """{program: mean <arm> W / mean ungated W} over the program's windows."""
    by = defaultdict(list)
    for w in windows:
        by[w["program"]].append(w)
    return {p: float(np.mean([w[f"{arm}_W"] for w in ws]) / np.mean([w["ungated_W"] for w in ws]))
            for p, ws in by.items()}


def budget_scale(ratio):
    """median over train of real dyn_W / median over train of ungated dyn_W (as part (a)'s run.py `budget_scale`)."""
    res = json.loads((part_a.TT / "result.json").read_text(encoding="utf-8"))["programs"]
    train = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]["train"]
    return float(np.median([res[p]["dyn_W"]["mean"] * ratio[p] for p in train])
                 / np.median([res[p]["dyn_W"]["mean"] for p in train]))


def cv_key(cs, die):
    """Everything part (a)'s `errors` depends on besides the code in this file: CV is reused only if all match."""
    files = [Path(part_a.__file__), Path(part_a.floor.__file__), *sorted((ROOT / "opentsense").rglob("*.py"))]
    code = {f.relative_to(ROOT).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    return {"case_set_sha256": cs.sha256(), "die": die, "seeds": list(part_a.SEEDS),
            "estimators": list(part_a.NAMES), "code_sha256": code}


def checked_windows(levels):
    """The levels file's window rows, after the controls in the module docstring; exits if any fails."""
    lv = json.loads(Path(levels).read_text(encoding="utf-8"))
    if lv["run"] != RUN or Path(lv["part_a"]).as_posix() != PART_A.relative_to(ROOT).as_posix():
        sys.exit(f"{levels}: run {lv['run']!r} / part (a) {lv['part_a']!r}, expected {RUN!r} on {PART_A.name}")
    windows = lv["windows"]
    emulated = {(a["program"], a["window"]): [a[f"{arm}_W"] for arm in ARMS]
                for a in map(json.loads, PART_A.read_text(encoding="utf-8").splitlines())}
    got = {(w["program"], w["window"]): [w[f"{arm}_W"] for arm in ARMS] for w in windows}
    if len(got) != len(windows) or got != emulated:   # one row per part (a) window, with part (a)'s exact values
        sys.exit(f"{levels}: window rows are not part (a)'s windows one for one")
    ref = json.loads(PART_A_SUMMARY.read_text(encoding="utf-8"))["ratios"]
    for arm in ("flop", "tree"):
        got = ratios(windows, arm)
        if got.keys() != ref[arm].keys() or max(abs(got[p] - ref[arm][p]) for p in got) > 1e-12:
            sys.exit(f"window rows do not reproduce part (a)'s {arm} ratios")
    return windows


def main(levels, out_dir):
    windows = checked_windows(levels)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    real = ratios(windows, "real")
    res = part_a.result_copy(real, out_dir / "result_real.json")
    k = budget_scale(real)
    arms = {"real": 1.0, "real_budget": k}       # G84's budget; budget scaled by the train-median real level (A27)
    old = out_dir / "summary.json"
    old = json.loads(old.read_text(encoding="utf-8"))["arms"] if old.exists() else {}
    summary = {"levels_sha256": hashlib.sha256(Path(levels).read_bytes()).hexdigest(), "ratios": {"real": real},
               "budget_scale": arms, "control_part_a_ratios_reproduced": True, "arms": {a: {} for a in arms}}
    for arm, scale in arms.items():
        for stack, die in part_a.STACKS.items():
            npz = out_dir / f"{stack}_{arm}.npz"
            t0 = time.time()
            spec = dataclasses.replace(part_a.make_cases.spec_v2(str(part_a.TT), stack), cpu_result_path=str(res),
                                       cpu_scale=scale)
            part_a.make_cases.main(str(npz), spec)
            print(stack, arm, "built", round(time.time() - t0), "s", flush=True)
            cs = CaseSet.load(npz)
            prev, key = old.get(arm, {}).get(stack), cv_key(cs, die)
            if prev and prev.get("cv_key") == key:   # same inputs and CV code: CV is deterministic per seed
                summary["arms"][arm][stack] = prev
                print(stack, arm, "cv reused", flush=True)
                continue
            t0 = time.time()
            row = {"cv_key": key, "errors": part_a.errors(cs, die)}
            row["cv_s"] = round(time.time() - t0)
            summary["arms"][arm][stack] = row
            print(stack, arm, "cv", row["cv_s"], "s", flush=True)
            (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    manifest.write(str(out_dir / "manifest.json"), {"script": "gates/f50/real/estimators.py", "levels": str(levels),
                                                   "seeds": list(part_a.SEEDS), "estimators": list(part_a.NAMES)})
    print("wrote", out_dir / "summary.json")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
