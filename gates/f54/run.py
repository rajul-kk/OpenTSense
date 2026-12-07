"""F54 gated run (registration.md): G110's estimators on G109's v2-g71 with the stretched CPU block replaced by a
floorplan of 13 x 13 real-scale Ibex cores at their own TT power (`dry/floorplan.py`, unchanged).

Steps: parse every CPU window report (`dry/parse.py`) into <out>; rebuild G109's v2-g71 through G84's make_cases
(parity) keeping every case's full power maps; per arm (`instance`, `uniform`) build by superposition on G109's pinned
g71.npz, check it against a direct solve of every case and record the builder checks; fit G110's full set on train and
score test once for both arms and for G109's g71.npz (harness parity against G110's record). Writes <out>/scores.json,
<out>/units/*.npz (G110's unit format) and the case sets under <out>/build.

`--dry-check` scores the cal split instead (runner check only; G109 cannot match G110's test record then).

Usage (repo root): python gates/f54/run.py <out dir> [--dry-check]
"""
import glob
import json
import os
import sys
import time

import numpy as np
from threadpoolctl import threadpool_limits

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f54.dry import floorplan as fp
from gates.f54.dry import parse
from gates.f56.dry import glitch
from gates.f56.run import summary_diff
from gates.g110 import run as g110
from opentsense import manifest
from opentsense.bench.cases import CaseSet

mc = fp.make_cases
ARMS = ("instance", "uniform")
REC = "gates/g110/record/gated/result.json"
G109_SHA = glitch.PARENT_SHA["g71"]
SCORE_THREADS = 4       # G110 scored with OMP_NUM_THREADS=4; G84's rebuild keeps the default count (G109's sha256)


def rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def own():
    """F54's files, the data its checks read, and every window report the parse reads."""
    return sorted({"gates/f54/run.py", "gates/f54/evaluate.py", "gates/f54/registration.md", "gates/f54/dry/parse.py",
                   "gates/f54/dry/floorplan.py", "gates/f56/dry/glitch.py", "gates/f56/run.py", "gates/g84/make_cases.py",
                   "gates/g110/run.py", REC, rel(fp.G109), "configs/stacks/g71_3d.yaml",
                   *(rel(os.path.join(mc.G71, p)) for p in ("runs/main/3d/operator/pact.A.npz", "inputs/maps.npz", "runs/main/3d_fields.npz")), rel(os.path.splitext(fp.G109)[0] + ".json"), rel(parse.LOC),
                   *(rel(p) for p in glob.glob(os.path.join(parse.RUN, "*", "power", "w*.txt")))})


def inputs():
    mods = {rel(m.__file__) for m in list(sys.modules.values())
            if getattr(m, "__file__", None) and os.path.abspath(m.__file__).startswith(ROOT + os.sep)}
    return {p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
            for p in sorted(mods | set(own()))}


def rebuild(path):
    """G84's make_cases with G109's arguments; returns (info, every case's {die: power map}) from its solver calls."""
    g84 = glitch.make_cases                       # the module glitch.build runs (loaded apart from fp.make_cases)
    calls, factor = [], g84.factor

    def capture():
        stack, dies, solve = factor()
        return stack, dies, lambda powers: (calls.append([{d: p[d].copy() for d in dies} for p in powers]), solve(powers))[1]
    g84.factor = capture
    try:
        info = glitch.build(path, "g71")
    finally:
        g84.factor = factor
    sizes = [len(c) for c in calls]               # G84: one plumbing solve, the cases in batches of 100, then the basis
    n = info["cases"]
    want = [1] + [min(100, n - k) for k in range(0, n, 100)]
    if sizes[:len(want)] != want:
        raise SystemExit(f"unexpected G84 solver calls {sizes[:8]}; nothing built")
    return info, [p for c in calls[1:len(want)] for p in c], sizes


def schedule_totals(progs, maps):
    """Per case, the sum of the 169 scheduled cores' window totals (floorplan_blocks' schedule, summed directly)."""
    rng = np.random.default_rng(fp.SEED)
    k = fp.NCORE * fp.NCORE
    off, idle = rng.integers(0, 10 ** 6, k), rng.random(k) < fp.IDLE_SHARE
    tot = {p: m.sum((1, 2)) for p, m in maps.items()}

    def core(p, s, j):
        t = tot["idle" if idle[j] else p]
        return t[(s * len(t) // mc.SEGS + off[j]) % len(t)]
    return np.array([sum(core(p, s, j) for j in range(k)) for p in progs for s in range(mc.SEGS)])


def main(out, dry_check=False):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    try:
        os.mkdir(out)                             # reserves the attempt: one per directory, even if it fails later
    except FileExistsError:
        raise SystemExit(f"{out} exists: one attempt per directory")
    t0 = time.time()
    start = inputs()
    if None in start.values():
        raise SystemExit(f"missing inputs: {[p for p, v in start.items() if v is None]}")
    split = "cal" if dry_check else "test"
    res = {"gate": "F54", "dry_check": dry_check, "split": split, "builds": {}, "scored": {}}

    wpath = os.path.join(out, "windows.npz")
    parse.main(wpath)
    W = np.load(wpath)
    cover = (W["dyn"].sum((1, 2)) + W["leak"].sum((1, 2))) / W["total"]
    progs_w = [str(k).split("/")[0] for k in W["keys"]]
    res["parse"] = {"windows": len(cover), "programs": len(set(progs_w)), "idle_windows": progs_w.count("idle"),
                    "max_abs_cover_minus_1": float(np.abs(cover - 1).max()),
                    "bins_nonnegative": bool((W["dyn"] >= 0).all() and (W["leak"] >= 0).all())}
    print("parse", json.dumps(res["parse"]), flush=True)

    base = CaseSet.load(fp.G109)
    info, full, calls = rebuild(os.path.join(out, "build", "g109_rebuild.npz"))
    a = {k: base.a[k] for k in base.a}
    stack, dies, solve = mc.factor()
    nx, ny = stack.grid
    act = np.load(os.path.join(mc.G71, "inputs", "maps.npz"))["act3"]
    (r0, c0), (r1, c1) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
    bs, cell_um = r1 - r0, float(stack.size_um[0] / nx)
    progs = list(dict.fromkeys(str(g) for g in a["group"]))
    old = fp.stretched_blocks(progs, bs, r0, c0, ny, nx)
    bi, ti = dies.index("bot"), dies.index("top")
    binsum = lambda M: M.reshape(len(M), mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((2, 4)).reshape(len(M), -1)
    dark = np.where(act, 0.0, 0.4 / (~act).sum())
    full_bot = np.array([c["bot"] for c in full])
    res["g109"] = {"sha256": base.sha256(), "is_registered": base.sha256() == G109_SHA,
                   "rebuild_sha256": info["sha256"], "rebuild_parity": info["sha256"] == G109_SHA,
                   "cases": len(full), "solver_call_sizes": calls[:8], "stretched_vs_rebuild_max_W": float(np.abs(old + dark - full_bot).max()),
                   "stretched_bins_vs_stored_max_W": float(np.abs(binsum(old) + binsum(dark[None])[0] - a["P"][:, bi]).max())}
    print("g109", json.dumps(res["g109"]), flush=True)
    g84_inputs = {k: v for k, v in info["inputs_sha256"].items() if not k.startswith(rel(out) + "/")}

    sens = a["sensors"]
    noise = a["readings"] - a["T"][:, sens[:, 0], sens[:, 1], sens[:, 2]]
    os.makedirs(os.path.join(out, "units"))
    block_tot = {}
    for arm in ARMS:
        maps = fp.core_maps(W, arm)
        new = fp.floorplan_blocks(progs, maps, cell_um, r0, c0, ny, nx)
        dP = new - old
        block_tot[arm] = new.sum((1, 2))
        inside = np.zeros((ny, nx), bool); inside[r0:r1, c0:c1] = True
        last = int((fp.NCORE * fp.PITCH_UM - 1e-9) // cell_um)
        dT = np.concatenate([solve([{d: (dP[i] if d == "bot" else np.zeros((ny, nx))) for d in dies}
                                    for i in range(k, min(k + 100, len(dP)))]) for k in range(0, len(dP), 100)])
        direct = np.concatenate([solve([{"top": full[i]["top"], "bot": dark + new[i]}
                                        for i in range(k, min(k + 100, len(dP)))]) for k in range(0, len(dP), 100)])
        b = dict(a)
        b["T"] = (a["T"] + dT).astype(np.float32)
        b["readings"] = a["readings"] + dT[:, sens[:, 0], sens[:, 1], sens[:, 2]]
        P = a["P"].copy(); P[:, bi] += binsum(dP).astype(np.float32); b["P"] = P
        cs = CaseSet(b)
        path = os.path.join(out, "build", f"g71_{arm}.npz")
        cs.save(path)
        cs = CaseSet.load(path)
        res["builds"][arm] = {
            "sha256": cs.sha256(),
            "block_W": [float(block_tot[arm].min()), float(block_tot[arm].max())],
            "conservation_max_W": float(np.abs(block_tot[arm] - schedule_totals(progs, maps)).max()),
            "cores_inside_block": bool(r0 + last < r1 and c0 + last < c1),
            "dP_zero_outside_block": bool((dP[:, ~inside] == 0).all()),
            "non_power_arrays_differing": [k for k in a if k not in ("T", "readings", "P") and not np.array_equal(cs.a[k], a[k])],
            "top_bins_equal": bool(np.array_equal(cs.P[:, ti], a["P"][:, ti])),
            "direct_solve_max_K": float(np.abs(cs.T.astype(np.float64) - direct).max()),
            "noise_residual_max_K": float(np.abs(cs.a["readings"] - cs.T[:, sens[:, 0], sens[:, 1], sens[:, 2]] - noise).max()),
            "bot_peak_rise_K": [float(cs.T[:, bi].max((1, 2)).min()), float(cs.T[:, bi].max((1, 2)).max())]}
        print(arm, json.dumps(res["builds"][arm]), flush=True)
        del new, dP, dT, direct, b, P
        with threadpool_limits(limits=SCORE_THREADS):
            meta, per, groups, dies_ = g110._score_seen(cs, g110.FULL_ESTS, split=split)
        g110._save_unit(os.path.join(out, "units", f"g71_{arm}.npz"), per, groups, dies_, meta)
        res["scored"][arm] = meta["case_set"]
        print(arm, "scored", round(time.time() - t0, 1), "s", flush=True)
    res["arm_block_total_max_diff_W"] = float(np.abs(block_tot["instance"] - block_tot["uniform"]).max())

    with threadpool_limits(limits=SCORE_THREADS):
        meta, per, groups, dies_ = g110._score_seen(base, g110.FULL_ESTS, split=split)
    g110._save_unit(os.path.join(out, "units", "g71_g109.npz"), per, groups, dies_, meta)
    res["scored"]["g109"] = meta["case_set"]
    want = json.load(open(os.path.join(ROOT, REC)))["primary"]["g71_ideal"]["estimators"]
    res["g109_vs_g110_max_abs_diff"] = {n: summary_diff(want.get(n, {}).get("summary", {}),
                                                        meta["estimators"].get(n, {}).get("summary", {}))
                                        for n in sorted(set(want) | set(meta["estimators"]))}
    print("g109 scored", round(time.time() - t0, 1), "s", flush=True)

    end = inputs()
    if end != start:
        raise SystemExit("inputs changed during the run (or a module loaded late); nothing recorded")
    changed = [p for p, h in g84_inputs.items() if manifest.file_sha256(os.path.join(ROOT, p)) != h]
    if changed:
        raise SystemExit(f"G84's inputs changed after it read them: {changed}; nothing recorded")
    res.update(inputs_sha256_start=start, inputs_sha256_end=end, g84_inputs_sha256=dict(sorted(g84_inputs.items())),
               wall_s=round(time.time() - t0, 1))
    manifest.write_json(g110._sanitise_json(res), os.path.join(out, "scores.json"))
    print("done", res["wall_s"], "s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], "--dry-check" in sys.argv[2:])
