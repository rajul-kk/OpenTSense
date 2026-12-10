"""F72 run: does the base die's posterior certainty rank sensor layouts on a 12-die stack, on unseen programs?

F68's runner (gates/f68/run.py) with the stack changed to F71's 12-die S2 (`depth.s2_n(11)`). Two modes:
  gated  the 6 fresh BEEBS programs (gates/f51/capture/runs/f72-v1), once only; every pinned input must match.
  dry    F68's 6 programs (spent), F68's seeds; must reproduce F71's 12-die cal result first.
Stages: (1) integrity: s2_n(8) equals G93's S2, the recipe on the 9-die operator rebuilds G109's S2 (readings within
READ_TOL), plumbing on both stacks; (2) G109's programs rebuilt on 12 dies (fit set) and the mode's programs (test
set), contract equal; (3) `layout2.evaluate` fitted on the 12 train programs, F68's validity checks. Verdicts as F68.
Usage (opentsense/): python gates/f72/run.py gated|dry [out dir]
"""
import contextlib
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import build_cases as bc  # noqa: E402
from gates.f68 import run as f68  # noqa: E402
from gates.g110.run import _sanitise_json, _write_json_atomic  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

spec = importlib.util.spec_from_file_location("depth", ROOT / "gates/f71/dry/depth.py")
depth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(depth)
l2, require, Invalid = f68.l2, f68.require, f68.Invalid

N_CORE = 11                                                   # 12 dies
PROGRAMS = ("mergesort", "duff", "frac", "compress", "dijkstra", "nettle-arcfour")   # draft.md "Eligibility"
CASE_SEED, LAYOUT_SEED = 7272, 7273
MODES = {"gated": {"programs": PROGRAMS, "capture": ROOT / "gates/f51/capture/runs/f72-v1", "seed": CASE_SEED,
                   "layout_seed": LAYOUT_SEED},
         "dry": {"programs": f68.PROGRAMS, "capture": f68.MODES["gated"]["capture"], "seed": f68.CASE_SEED,
                 "layout_seed": f68.LAYOUT_SEED}}
SPENT = f68.SPENT | set(f68.PROGRAMS)                         # F46's, F51's and F68's test programs
F71 = ROOT / "gates/f71/dry/out/depth.json"                   # dry mode reproduces its n11 cal result
OUT, RECORD = ROOT / "gates/f72/runs/main", ROOT / "gates/f72/record/gated"
PINS = ROOT / "gates/f72/pins.json"
PINS_SHA = "117ac7b852683d95b6adee7fda8cbe3c0518dd7e006c8e48449510dde479d420"


def g109_on(ctx, g109):
    """G109's programs on ctx's stack with G109's recipe and seed (check_reproduces_g109's build)."""
    rng = np.random.default_rng(bc.mc.SEED)
    powers, P_bins, meta = bc.workload_powers(ctx, *g109[:3], g109[4], rng)
    return bc.case_set(ctx, powers, P_bins, meta, rng, [g109[3][x[0]] for x in meta], "x")


def build(mode, hashed, g109_s2):
    """(12-die G109 fit set, 12-die test set of the mode's programs, readings deviation from G109's S2 in K)."""
    m = MODES[mode]
    with contextlib.redirect_stdout(open(os.devnull, "w")):
        require(bc.check_dyn_reader(hashed), "dyn reader")
        g109 = bc.g109_inputs(hashed)
        for p in g109[0]:
            bc.dyn_mean(bc.G109_RUN, p, hashed)
        hashed(bc.mc.G84_SPLIT)
        depth.check_identity()
        ctx9, ctx = depth.context(8, hashed), depth.context(N_CORE, hashed)
        dev = f68.same_set(g109_on(ctx9, g109), g109_s2, "G109's S2", skip=("tag",))
        g = g109_on(ctx, g109)
    require(max(max(c["plumb"].values()) for c in (ctx9, ctx)) <= bc.PLUMB_K, f"plumbing above {bc.PLUMB_K} K")
    progs = m["programs"]
    require(len(set(progs)) == len(progs) == 6, "not the registered program count")
    require(not set(progs) & set(g109[0]), "a program is among G109's")
    require(mode == "dry" or not set(progs) & SPENT, "a program is among F46's, F51's or F68's")
    dyn = {p: bc.dyn_mean(m["capture"], p, hashed) for p in progs}
    tl = {p: bc.timeline(m["capture"], p, hashed) for p in progs}
    rng = np.random.default_rng(m["seed"])
    powers, P_bins, meta = bc.workload_powers(ctx, progs, dyn, tl, g109[4], rng)
    return g, bc.case_set(ctx, powers, P_bins, meta, rng, "test", "unseen-workload"), dev


def check_f71(g, hashed):
    """The 12-die fit set's cal evaluation equals F71's recorded n11 result (dry mode's reproduction check)."""
    ref = json.loads(Path(hashed(str(F71))).read_text(encoding="utf-8"))[f"n{N_CORE}"]
    got = l2.evaluate(g, g.idx("train"), g, g.idx("cal"), l2.SEED)
    require(all(np.isclose(got["pooled"][k], ref["pooled"][k], rtol=0, atol=1e-9) for k in ref["pooled"]),
            "12-die cal result differs from F71's")


def main(mode, out=None):
    t0 = time.time()
    out = Path(out) if out else OUT
    if mode == "gated":
        for d in (out, RECORD):
            if d.exists() and any(d.iterdir()):
                sys.exit(f"{d} is not empty: F72 runs once")
        RECORD.mkdir(parents=True, exist_ok=True)
        (RECORD / "started").open("x").close()                # kept on a crash: a second start refuses
    out.mkdir(parents=True, exist_ok=True)
    sha, pinned = {}, {}

    def hashed(path):
        rel, h = Path(path).resolve().relative_to(ROOT).as_posix(), manifest.file_sha256(path)
        require(mode == "dry" or pinned.get(rel) == h, f"{rel} unpinned or changed at read")
        sha[rel] = h
        return path

    result = {"gate": "F72", "mode": mode, "verdict": "INVALID", "reason": None}
    try:
        if mode == "gated":
            require(PINS_SHA is not None and manifest.file_sha256(str(PINS)) == PINS_SHA, "pins not registered")
            pinned.update(json.loads(PINS.read_text(encoding="utf-8")))
            f68.check_pins(pinned)
        g109_s2 = CaseSet.load(str(hashed(str(ROOT / "gates/g109/runs/gated/s2.npz"))))
        g, cs, result["g109_readings_dev_K"] = build(mode, hashed, g109_s2)
        f68.check_contract(cs, g)
        result["cases_sha256"], result["fit_sha256"] = cs.sha256(), g.sha256()
        if mode == "dry":
            check_f71(g, hashed)
        tr = g.idx("train")
        require(len(np.unique(g.group[tr])) == 12, "G109 train is not 12 programs")
        res = l2.evaluate(g, tr, cs, np.arange(cs.N), MODES[mode]["layout_seed"])
        diag = f68.validity(res, g, tr, cs)
        if mode == "gated":
            f68.check_pins(pinned)
        result.update(res, diagnostics=diag, verdict=f68.verdict(res))
    except (SystemExit, Exception) as e:
        result["reason"] = str(e.code) if isinstance(e, SystemExit) else str(e) if isinstance(e, Invalid) else repr(e)
    result["inputs_sha256"] = dict(sorted(sha.items()))
    result["wall_s"] = round(time.time() - t0, 1)
    _write_json_atomic(_sanitise_json(result), out / "result.json")
    if mode == "gated":
        RECORD.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out / "result.json", RECORD / "result.json")
    if "pooled" in result:
        l2.report(result)
    print("verdict", result["verdict"], result["reason"] or "", json.dumps(result.get("bars", {})))
    return 1 if result["verdict"] == "INVALID" else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
