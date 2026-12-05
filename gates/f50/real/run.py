"""F50b gated run: G110's frozen estimators on the real clock-gated power levels, scored once on the test programs.

Per program, ratio = mean real gated W / mean ungated W over its windows: train/cal from the dry levels file
(`dry/levels-v1.json`, checked by `estimators.py checked_windows`), test from the sealed capture's power reports
(`runs/<run>/<program>/power/wNNN.txt`, summed by `compare_levels.py window_row`) against part (a)'s test rows
(`gates/f50/runs/gated/gating-test.jsonl`). dyn_W scaled by the ratio; g71 and S2 case sets rebuilt and scored through
part (a)'s `run.py build_and_score` (G84's make_cases, G110's `_score_seen`). Arms: `ungated` (control), `real` (gated,
G84's budget), `real_budget` (budget x train-median real level, reported).
One pass: refuses non-empty output or record directories (part (a)'s `build_and_score` reuses cached units); any
refusal after that writes a FAIL record with its reason.
Controls, in order, before any score: (1) pinned inputs and capture scripts; the sealed run's inputs equal traincal's
and hash the layout files read here; each test program
exited 0 with G109's RESULT line; its power files, part (a)'s test rows and G109's windows are the same (program,
window) keys one for one, and every report is complete (`check_power.py`). (2) part (a)'s test flop and tree ratios
recomputed from its test rows match its record to 1e-12; the train-median real level reproduces BUDGET_K to 1e-12.
(3) the ungated arm's test scores equal G110's record within 1e-6 (part (a)'s `control`).
Bar: `real - ungated` peak error <= +0.03 K for ridge_map and field_model on g71 and S2 (missing or non-finite fails).
Reported: `real_budget - ungated`, `real - flop` and `real - tree` (part (a)'s pinned units), landing and map r.
Usage (from opentsense/): python gates/f50/real/run.py <sealed run id> <out dir> <record dir>
"""
import hashlib
import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def _load(name, rel):
    """Load a sibling gate script by path under a unique name (several share file names: L101)."""
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


part_a = _load("f50_part_a_run", "gates/f50/run.py")         # build_and_score, control, check_pinned's sha256
real_est = _load("f50b_estimators", "gates/f50/real/estimators.py")
levels = _load("f50b_compare_levels", "gates/f50/real/compare_levels.py")
check_power = _load("f50b_check_power", "gates/f50/real/check_power.py")
from gates.g110 import run as g110
from opentsense import manifest

if Path(part_a.dry.__file__).resolve() != (ROOT / "gates/f50/dry/estimators.py").resolve():
    raise ImportError(f"part (a) imported the wrong estimators module: {part_a.dry.__file__}")

RUNS = ROOT / "gates/f50/real/runs"
G = ROOT / "gates/g81b/runs/g109-ibex-tt"
LEVELS = "gates/f50/real/dry/levels-v1.json"
GATING_TEST = "gates/f50/runs/gated/gating-test.jsonl"
PART_A_RECORD = "gates/f50/record/gated/result.json"
PART_A_UNITS = "gates/f50/runs/gated/units"
TEST = ("matmult-int", "md5sum", "nsichneu", "qrduino")
PINNED = {                                       # registration section 2 (A2)
    "gates/f50/real/runs/traincal/inputs.sha256": "dbc4f6c848163f530b302067dcbfecc3af5eadd42d942f56ed87cab9e79e7010",
    LEVELS: "32777a835fbe4bda55d47c6f38cafc96f826c291399c6181c6aa5149b5bb901f",
    GATING_TEST: "b51bcd11689ccf3326bfae2df6cfdaa3187aa85f22b5c4e943e0172d54432353",
    "gates/g110/record/gated/result.json": "b88d5c6266ebd61a01f310d2c3d259c5128e6e2c8742024e46bece07df836f83",
    "gates/g81b/runs/g109-ibex-tt/result.json": "4f1978cb6de4679441b7ff2a03735a7cd0a3289620a19d0c7d2e267aee12949c",
    "gates/g84/dry/cases.json": "7cfeaae460fca0b0db4cf061c1328f41e0cb0889d8428bea2515212fbea34add",
    "gates/g84/make_cases.py": "03defb21a0b6d5d8422a5ba5a5ba471ef7bedbe318d8f304e0d55499747f39b4",
    "gates/g81b/runs/g109-ibex-tt/matmult-int/run.log": "64bd83f54af6cc0b15883c6ca7357da5a3a6d48ff7963fb4daf162648f8a0563",
    "gates/g81b/runs/g109-ibex-tt/md5sum/run.log": "0efb2189f101b12bf713e489e2cf399939aa06472673a7327dadac8cb1a68a34",
    "gates/g81b/runs/g109-ibex-tt/nsichneu/run.log": "21423e6b8cd19e323f834aeec04e679f0acc8ba04f40b245a9cc9462eaef64cf",
    "gates/g81b/runs/g109-ibex-tt/qrduino/run.log": "1ab0cafa687f5e28562831251d42fb59a8bea4756c1c584bfbd0998922054a97",
    PART_A_RECORD: "6e82fc425a53be118f5853b514fdc6e8859075bdc8c36cdf37adf20be2b9dd9e",
    f"{PART_A_UNITS}/g71_flop.npz": "c31375a3ae5ca73e9cbd5176fd19abcbfce78fdf9659320f97805fd20eda313b",
    f"{PART_A_UNITS}/g71_flop.json": "925f6a12377626342e678ae0a212d7cd3d27dee6d537ee396818d0d4768acc77",
    f"{PART_A_UNITS}/g71_tree.npz": "a8cfd3fda4556589d43afcd02ec59a76cd6e87579e8ec84d64b7c84d8e069fd0",
    f"{PART_A_UNITS}/g71_tree.json": "ff79fe4e61455ece840f5ae250e927d3e8c50258ffa979a4de3e748af90ce91e",
    f"{PART_A_UNITS}/s2_flop.npz": "fcf1023bbb66d4cbdf45b0c990ff21a5b8cde415471efbc5ce4b83943cc4c847",
    f"{PART_A_UNITS}/s2_flop.json": "ddabafded4b074d9e3c069513b3e8439eed61a51d8ed2118e12bd15a3e318d7a",
    f"{PART_A_UNITS}/s2_tree.npz": "d8a0c7a54ffd8699228e746370f1d2b7df6ccd3ea9b3188d1a252d7435c70ae3",
    f"{PART_A_UNITS}/s2_tree.json": "bb8ee2c875cd8f5311857a0bffeeb585002eb6fc12369798147d1152ddb68824",
    "gates/f50/real/check_power.py": "885d257d63146ff91b4cc173e9b2a5e8f6ebad0b23345db2f5baa143527551b8",   # capture rules
    "gates/f50/real/capture.sh": "2309de947c0ef7603496dcd8357be3fad69ff5fd0538c8a392b0eecebf40641f",
    "gates/f50/real/capture_each.sh": "e4e15d3d749bccf36e3e7ced2a3bed2af7eae085775964b8b51a7ffc03909912",
}
ANNOTATED = 56289                                # pins annotated in every traincal window (capture.sh ANN)
BUDGET_K = 0.5946732950077516                    # train-median real level (dry/est-v1/summary.json)
TOL = 1e-12
BAR_K = 0.03                                     # registered: real - ungated peak error <= +0.03 K
BAR_ESTS = ("ridge_map", "field_model")
METRICS = ("peak_err_K", "pow_rel")
CONTRASTS = {"real": "ungated", "real_budget": "ungated", "real-vs-flop": "flop", "real-vs-tree": "tree"}


def check_pinned():
    bad = [p for p, h in PINNED.items() if manifest.file_sha256(ROOT / p) != h]
    if bad:
        sys.exit(f"inputs differ from the registration: {bad}")


def load_rows(rel):
    return [json.loads(x) for x in (ROOT / rel).read_text(encoding="utf-8").splitlines() if x.strip()]


def result_line(log):
    lines = [x for x in Path(log).read_text(errors="replace").splitlines() if x.startswith("RESULT")]
    return lines[0] if len(lines) == 1 else None


def check_capture(run, test_rows):
    """Control 1 (module docstring): exits with the reason if the sealed capture is not complete and aligned."""
    if (run / "inputs.sha256").read_bytes() != (RUNS / "traincal/inputs.sha256").read_bytes():
        sys.exit(f"{run}: inputs differ from traincal's")
    recorded = (run / "inputs.sha256").read_text(encoding="utf-8")
    for f in (levels.LOC, levels.LOC.parents[1] / "sim/ibex/netlist.v"):   # the layout files scored are the captured ones
        if hashlib.sha256(f.read_bytes()).hexdigest() not in recorded:
            sys.exit(f"{f} differs from the one hashed in {run / 'inputs.sha256'}")
    keys = [(r["program"], r["window"]) for r in test_rows]
    want = []
    for p in TEST:
        if not (run / p / "done").exists() or result_line(run / p / "run.log") != result_line(G / p / "run.log") \
                or result_line(G / p / "run.log") is None:
            sys.exit(f"{run / p}: simulation did not finish with G109's RESULT line")
        n = len((G / "windows" / f"{p}.txt").read_text().split())
        if f"WINDOWS written={n} requested={n} truncated=0" not in (run / p / "run.log").read_text(errors="replace"):
            sys.exit(f"{run / p}: not every window was written in full")
        want += [(p, f"w{i:03d}") for i in range(n)]
    have = [(p, f.stem) for p in TEST for f in (run / p / "power").glob("w*.txt")]
    if not (len(set(keys)) == len(keys) and sorted(keys) == sorted(want) == sorted(have)):
        sys.exit("power files, part (a)'s test rows and G109's windows are not the same keys one for one")
    for p, w in keys:
        why = check_power.problem(levels.LOC, run / p / "power" / f"{w}.txt", ANNOTATED)
        if why:
            sys.exit(f"{p}/{w}: {why}")


def check_part_a_ratios(test_rows, record_ratios):
    """Control 2a: part (a)'s test flop and tree ratios, recomputed from its test rows, equal its record's."""
    got = part_a.dry.arm_ratios(test_rows)
    for arm in ("flop", "tree"):
        for p in TEST:
            if not abs(got[arm][p] - record_ratios[arm][p]) <= TOL:
                sys.exit(f"{arm} ratio of {p}: {got[arm][p]} from the test rows, {record_ratios[arm][p]} recorded")


def check_budget(k):
    """Control 2b: the train-median real level equals the dry run's."""
    if not abs(k - BUDGET_K) <= TOL:
        sys.exit(f"budget scale {k}, registered {BUDGET_K}")


def real_rows(run, test_rows):
    """Per test window: compare_levels.py's real row (real_W, landing, map r) plus part (a)'s three levels."""
    box, pos = levels.maps.read_locations(levels.LOC)
    icgs = levels.icg_names()
    out = []
    for a in test_rows:
        row = levels.window_row(a, run / a["program"] / "power" / f"{a['window']}.txt", box, pos, icgs)
        out.append({"program": a["program"], "window": a["window"], **row,
                    **{f"{arm}_W": a[f"{arm}_W"] for arm in levels.ARMS}})
    return out


def contrast(u, base, die, n, metric):
    """G110 group bootstrap of u - base on `die`, paired by group; None if missing; flagged if non-finite or if
    either side lacks one of the test groups (the statistic is a mean over all of them)."""
    if metric not in u["per"][n] or metric not in base["per"][n]:
        return None
    a, b = u["per"][n][metric][:, u["dies"].index(die)], base["per"][n][metric][:, base["dies"].index(die)]
    if not (np.isfinite(a).all() and np.isfinite(b).all()):
        return {"diff": None, "non_finite": True}
    ga, gb = g110.group_medians(a, u["groups"]), g110.group_medians(b, base["groups"])
    if set(ga) != set(gb) or len(ga) != len(TEST):
        return {"diff": None, "groups_mismatch": [sorted(map(str, ga)), sorted(map(str, gb))]}
    return g110.bootstrap_from_group_medians(ga, gb)


def contrasts(units):
    """{stack/name/estimator/metric: contrast} for every pair in CONTRASTS, on each stack's primary die."""
    out = {}
    for stack, die in part_a.STACKS.items():
        for name, ref in CONTRASTS.items():
            arm = name.split("-")[0]
            for n in part_a.NAMES:
                for metric in METRICS:
                    c = contrast(units[f"{stack}_{arm}"], units[f"{stack}_{ref}"], die, n, metric)
                    if c is not None:
                        out[f"{stack}/{name}/{n}/{metric}"] = c
    return out


def bar_checks(con):
    """The registered bar per stack and gated estimator; a missing or non-finite contrast is not met."""
    bar = {}
    for s in part_a.STACKS:
        for n in BAR_ESTS:
            d = (con.get(f"{s}/real/{n}/peak_err_K") or {}).get("diff")
            bar[f"{s}/{n}"] = d is not None and bool(np.isfinite(d)) and d <= BAR_K
    return bar


def write_record(result, out, record):
    g110._write_json_atomic(g110._sanitise_json(result), out / "result.json")
    manifest.write(str(out / "manifest.json"), {"script": "gates/f50/real/run.py", "run": result["run"],
                                               "pinned": PINNED, "estimators": list(part_a.NAMES)})
    record.mkdir(parents=True, exist_ok=True)
    for f in ("result.json", "manifest.json"):
        shutil.copyfile(out / f, record / f)


def main(run_id, out_dir, record_dir):
    t_start = time.time()
    out, record = Path(out_dir), Path(record_dir)
    for d in (out, record):                     # one pass: part (a)'s build_and_score would reuse any cached unit
        if d.exists() and any(d.iterdir()):
            sys.exit(f"{d} is not empty: the sealed run starts from fresh output and record directories")
    out.mkdir(parents=True, exist_ok=True)
    result = {"gate": "F50b", "run": run_id, "verdict": "FAIL", "failed_control": None}
    try:                                        # any refusal from here on is recorded as a FAIL
        check_pinned()                          # checks that read no test-program data first
        test_rows = load_rows(GATING_TEST)
        check_part_a_ratios(test_rows, json.loads((ROOT / PART_A_RECORD).read_text(encoding="utf-8"))["ratios"])
        train_cal = real_est.checked_windows(ROOT / LEVELS)
        k = real_est.budget_scale(real_est.ratios(train_cal, "real"))   # train programs only
        check_budget(k)
        run = RUNS / run_id
        check_capture(run, test_rows)
        tests = real_rows(run, test_rows)
        result.update(score(out, train_cal, tests, k))
    except (SystemExit, Exception) as e:       # a missing file or crash after the test read is a FAIL too
        result["failed_control"] = str(e.code) if isinstance(e, SystemExit) else repr(e)
        write_record(result, out, record)
        raise
    result["wall_s"] = round(time.time() - t_start, 1)
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    result["peak_rss_GB"] = None if peak is None else round(peak / 2**30, 3)
    write_record(result, out, record)
    print("verdict", result["verdict"], "control", result["control_pass"], json.dumps(result["bar"]))


def score(out, train_cal, tests, k):
    """Arms built and scored, control 3, contrasts, bar and verdict (the module docstring)."""
    ratio = real_est.ratios(train_cal + tests, "real")
    if set(ratio) != set(part_a.split_of()):
        sys.exit("every program needs a real ratio")
    g110_rec = json.loads(part_a.G110_RECORD.read_text(encoding="utf-8"))["primary"]
    result = {"ratios": {"real": ratio}, "budget_scale": {}, "units": {}}
    for arm, (r, scale) in {"ungated": ({}, 1.0), "real": (ratio, 1.0), "real_budget": (ratio, k)}.items():
        result["budget_scale"][arm] = scale
        res = part_a.dry.result_copy(r, out / f"result_{arm}.json")
        for stack in part_a.STACKS:
            result["units"][f"{stack}_{arm}"] = part_a.build_and_score(out, stack, arm, res, scale)
            print(stack, arm, "scored", flush=True)
    for stack in part_a.STACKS:
        for arm in ("flop", "tree"):
            result["units"][f"{stack}_{arm}"] = g110._load_unit(ROOT / PART_A_UNITS / f"{stack}_{arm}.npz",
                                                                 part_a.NAMES)
    result["control"], ok = part_a.control(result["units"], g110_rec)
    result["control_pass"] = ok
    result["contrasts"] = contrasts(result["units"])
    result["bar"] = bar_checks(result["contrasts"])
    result["verdict"] = "PASS" if ok and all(result["bar"].values()) else "FAIL"
    result["test_levels"] = {p: levels.summarise([{k2: v for k2, v in w.items() if k2 not in ("program", "window")}
                                                  for w in tests if w["program"] == p]) for p in TEST}
    for u in result["units"].values():
        del u["per"]
        u["groups"] = [str(g) for g in u["groups"]]
    return result


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
