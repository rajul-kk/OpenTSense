"""F55 gated run: G110's cva6 unseen-design results with cva6's cache macros at CACTI 7 power.

1. Per window k0-k4: CACTI power per macro (`dry/power.window`) from the pinned counts and CACTI records, with their
   hygiene checks.
2. G109's shared g71 context (`amend_cases._g71_common`); G75's cva6 maps (`load_cva6_maps`) rebuilt through the
   unchanged `build_cva6` must reproduce G109's cva6.npz sha256.
3. Per arm (cell type x scale): the 8 macro lines replaced (`dry/maps.replace_macros`), tiled as G109 tiles, each map
   rescaled to G75's total for its kernel (so only the shape changes), built through `build_cva6` (seed 1091).
4. G110's estimators fitted on G109's g71 train split (4 BLAS threads, as G110); the G75 rebuild scored for parity
   with G110's cva6 unit, then every arm (skipped with --dry-check, which builds and checks only).
Usage (repo root): python gates/f55/run.py <out_dir> [--dry-check]; then python gates/f55/evaluate.py <out_dir>
"""
import json
import os
import re
import sys
import time

import numpy as np
from threadpoolctl import threadpool_info, threadpool_limits

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from gates.f55.dry import maps as dmaps  # noqa: E402
from gates.f55.dry import power as dpower  # noqa: E402
from gates.f56.run import summary_diff  # noqa: E402
from gates.g109 import amend_cases as ac  # noqa: E402
from gates.g109 import check  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.power import maps as pmaps  # noqa: E402

CVA6_SHA = "68fe61519c762dd94999b05df0959ef80cfea792599d9fec4a0b1e2557783e39"
G71 = "gates/g109/runs/gated/g71.npz"
G110_CVA6 = "gates/g110/runs/gated/units/cva6.json"
G110_CVA6_NPZ = "gates/g110/runs/gated/units/cva6.npz"   # per-case arrays the g75 arm must reproduce
OMP = "4"                                     # G110 and G109 launched with OMP_NUM_THREADS=4 (g110/README.md, g109/amend.md)
PIN_KEYS = {"from_record", "inputs", "builds", "cacti", "versions"}
KERNELS = ("k0", "k1", "k2", "k3", "k4")
THREADS = 4                                   # BLAS threads for builds (G109 amend.md: OMP_NUM_THREADS=4; the SuperLU solve sums differently at other counts) and fits (G110)
CACTI_IMAGE = "opentsense:f55-cacti"            # the image dry/cacti_sweep.py ran (dry/make_pins.py pins its id)
PINS = "gates/f55/pins.json"                  # reviewed inputs and every arm's build sha256, frozen from the last dry check (dry/make_pins.py)
VCDS = [f"../../_build/g52/sim/vcd_ic/w{k}.vcd" for k in range(5)]
G71_COMMON = ["configs/stacks/g71_3d.yaml", "gates/g71/runs/main/3d/operator/pact.A.npz", "gates/g71/inputs/maps.npz",
              "gates/g71/runs/main/3d_fields.npz", "gates/g100/record/tpu-800/maps.npz"]   # read by ac._g71_common
ARMS = tuple(dmaps.arm_tag(a) for a in dmaps.ARMS)
ALL = (*g110.FULL_ESTS, "mlp_3seed")
SCORE_PARITY = {"mlp": 1e-6, "other": 1e-9}   # G75 arm vs G110's unit: MLP fits 1e-6, deterministic fits 1e-9
GROUPS = [f"cva6_{k}" for k in ac.CVA6_KERNELS]


def rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def own(dry_check=False):
    """F55's files, the dry records it reads, and the parents' files and data (the dry check runs before the
    registration and evaluator exist)."""
    d = "gates/f55/dry/"
    gate = ["gates/f55/run.py"] + ([] if dry_check else ["gates/f55/evaluate.py", "gates/f55/registration.md", PINS])
    return sorted({*gate, d + "counts.py",
                   d + "cacti_sweep.py", d + "power.py", d + "maps.py", d + "cacti_stock.cfg", d + "out/cacti.json",
                   *(f"{d}out/counts_k{k}.json" for k in range(5)), *(f"{d}out/cacti_cfg/{t}.out" for t in cacti_runs()),
                   *(f"{d}out/cacti_cfg/{t}.cfg" for t in cacti_runs()), d + "out/maps.json",
                   "gates/g109/amend_cases.py", "gates/g109/check.py", "gates/g84/make_cases.py", "gates/g110/run.py",
                   G71, G110_CVA6, G110_CVA6_NPZ, *G71_COMMON, "gates/g109/runs/amend/cva6.npz", "gates/g75/record/result.json",
                   *(f"gates/g75/runs/main/power/cva6_{k}.txt" for k in KERNELS), rel(dmaps.LOC), *VCDS,
                   "docker/Dockerfile.f55", "docker/versions.env"})


def cacti_runs():
    return sorted(json.load(open(os.path.join(ROOT, "gates/f55/dry/out/cacti.json")))["runs"])


def inputs(dry_check=False):
    mods = {rel(m.__file__) for m in list(sys.modules.values())
            if getattr(m, "__file__", None) and os.path.abspath(m.__file__).startswith(ROOT + os.sep)}
    return {p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
            for p in sorted(mods | set(own(dry_check)))}


def num(x):
    """A JSON number as float; anything else (None, bool, str) as nan so a check on it fails."""
    try:
        return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else float("nan")
    except OverflowError:
        return float("nan")


def within(x, hi):
    """x is a finite JSON number in [0, hi]."""
    return bool(0.0 <= num(x) <= hi)


def pins_complete(pins):
    """Every PINS section present and filled: every dry-check input, six builds, the versions, the CACTI provenance."""
    sha = lambda x: isinstance(x, str) and re.fullmatch(r"(sha256:)?[0-9a-f]{64}", x) is not None
    return (isinstance(pins, dict) and set(pins) == PIN_KEYS and isinstance(pins["inputs"], dict)
            and isinstance(pins["from_record"], str) and pins["from_record"].startswith("gates/f55/dry/")
            and set(own(dry_check=True)) <= set(pins["inputs"]) and all(sha(v) for v in pins["inputs"].values())
            and isinstance(pins["builds"], dict) and set(pins["builds"]) == {"g75", *ARMS}
            and all(sha(v) for v in pins["builds"].values())
            and isinstance(pins["versions"], dict) and set(pins["versions"]) == set(versions())
            and isinstance(pins["cacti"], dict) and set(pins["cacti"]) == {"image", "image_id", "binary_sha256", "tech_22nm_sha256"}
            and pins["cacti"]["image"] == CACTI_IMAGE
            and all(sha(pins["cacti"][k]) for k in ("image_id", "binary_sha256", "tech_22nm_sha256")))


def load_pins():
    """PINS if complete, None when the file is absent (allowed only in a dry check); anything else stops the run."""
    p = os.path.join(ROOT, PINS)
    if not os.path.exists(p):
        return None
    pins = json.load(open(p))
    if not pins_complete(pins):
        raise SystemExit(f"{PINS} is not a complete pin manifest")
    return pins


def versions():
    import platform
    import scipy
    import sklearn
    import threadpoolctl
    return {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
            "sklearn": sklearn.__version__, "threadpoolctl": threadpoolctl.__version__}


def g75_array_diff(unit_npz):
    """{array key: max |g75 unit - G110's cva6 unit|} over identical key sets (inf if keys, shapes or nan positions
    differ); non-float arrays (groups, dies) 0 if equal else inf."""
    with np.load(unit_npz) as a, np.load(os.path.join(ROOT, G110_CVA6_NPZ)) as b:
        if set(a.keys()) != set(b.keys()):
            return {"_keys": float("inf")}
        out = {}
        for k in a.keys():
            x, y = a[k], b[k]
            if x.dtype.kind != "f" or y.dtype.kind != "f":
                out[k] = 0.0 if x.shape == y.shape and bool((x == y).all()) else float("inf")
            elif x.shape != y.shape or not np.array_equal(np.isnan(x), np.isnan(y)):
                out[k] = float("inf")
            else:
                d = np.abs(x.astype(np.float64) - y.astype(np.float64))[~np.isnan(x)]
                out[k] = float(d.max()) if d.size else 0.0
        return out


def arrays_parity_ok(d):
    return bool(d) and all(within(x, SCORE_PARITY["mlp" if k.startswith("mlp") else "other"]) for k, x in d.items())


def hygiene(counts, cacti):
    """Counts: no X enable, 999 edges per macro; CACTI: rc 0, finite positive numbers, access inside the clock."""
    x = max(n["x_enable"] for c in counts.values() for n in c["macros"].values())
    edges = sorted({e for c in counts.values() for e in c["clk_rising"].values()})
    fields = ("read_nJ", "write_nJ", "leak_mW", "gate_leak_mW", "access_ns")
    good = all(r["rc"] == 0 and all(isinstance(r[f], float) and np.isfinite(r[f]) and r[f] > 0 for f in fields)
               and r["access_ns"] < dpower.PERIOD_S * 1e9 for r in cacti.values())
    return {"x_enable_max": x, "clk_edges": edges, "cacti_runs": len(cacti), "cacti_ok": bool(good)}


def arm_maps(pw, box, pos, g75_totals):
    """{arm tag: {kernel: 32x32 map rescaled to G75's total}} for the built kernels (k0-k2), plus replacement and
    tiling checks for every window k0-k4. The g75 arm (no replacement) comes first and sets the unlocated names."""
    out, checks, g75_unloc = {}, {}, {}
    for arm in [None] + dmaps.ARMS:
        tag, maps, chk = dmaps.arm_tag(arm), {}, {}
        for k in KERNELS:
            inst, _ = pmaps.read_power(ac.G75_POWER_DIR / f"cva6_{k}.txt")
            cur, macros = dmaps.replace_macros(inst, pw[k], arm)
            M, miss = pmaps.tile_map(cur, box, pos, dmaps.GRID)
            located = sum(v[3] for n, v in cur.items() if n in pos)
            changed = sorted(n for n in inst if cur[n] != inst[n])
            unloc = sorted(n for n in cur if n not in pos)
            g75_unloc.setdefault(k, unloc)
            chk[k] = {"lines_changed": len(changed), "changed_are_macros": set(changed) <= set(macros),
                      "macros": len(set(macros)), "macros_located": all(m in pos for m in macros),
                      "unlocated": miss, "unlocated_as_g75": unloc == g75_unloc[k],
                      "tile_vs_located_rel": abs(float(M.sum()) - located) / located,
                      "macro_W": sum(cur[m][3] for m in macros), "raw_total_W": float(M.sum())}
            if k in ac.CVA6_KERNELS:
                maps[k] = M * (g75_totals[k] / M.sum())
        out[tag], checks[tag] = maps, chk
    return out, checks


def prechecks(s, pins=None):
    """Validity checks on a run record that need no scores (also used by the evaluator). Every entry must be True.
    With `pins` (PINS; required for a gated run): the reviewed inputs and every arm's build sha256."""
    h, rep, b = s["hygiene"], s["replacement"], s["builds"]
    ok_rep = lambda r: (r["lines_changed"] == 8 and r["changed_are_macros"] is True and r["macros"] == 8
                        and r["macros_located"] is True and r["unlocated_as_g75"] is True
                        and within(r["tile_vs_located_rel"], 1e-6))
    out = {
        "counts_no_x_999_edges": h["x_enable_max"] == 0 and h["clk_edges"] == [999],
        "cacti_12_ok": h["cacti_runs"] == 12 and h["cacti_ok"] is True,
        "plumbing": s["plumb_limit_K"] == check.PLUMB_K and set(s["plumbing_max_dT_K"]) == {"top", "bot"}
                    and all(within(x, check.PLUMB_K) for x in s["plumbing_max_dT_K"].values()),
        "g75_map_parity": within(s["g75_map_parity_max_W"], 1e-12),
        "g75_arm_untouched": set(rep.get("g75", {})) == set(KERNELS) and all(
            r["lines_changed"] == 0 and r["macros_located"] is True for r in rep["g75"].values()),
        "replacement_8_macros": set(rep) == {"g75", *ARMS} and all(
            set(rep[a]) == set(KERNELS) and all(ok_rep(r) for r in rep[a].values()) for a in ARMS),
        "g75_rebuild_parity": s["g75_rebuild_parity"] is True and b["g75"]["sha256"] == CVA6_SHA,
        "builds_60_test_3_groups": set(b) == {"g75", *ARMS} and all(
            x["cases"] == 60 and x["all_test_unseen"] is True and x["groups"] == GROUPS
            and len(x["group_order"]) == 60 and set(x["group_order"]) == set(GROUPS) for x in b.values()),
        "g71_as_pinned": s["g71_sha256"] == g110.PINNED_SHAS[G71],
        "omp_threads_as_g110": s["omp_num_threads"] == OMP,
    }
    if pins is not None:
        start, pb = s["inputs_sha256_start"], pins["builds"]
        gated_only = set(own()) - set(own(dry_check=True))    # evaluator, registration, pins: not in a dry check
        out["inputs_as_reviewed"] = (set(start) - gated_only == set(pins["inputs"])
                                     and all(start.get(p) == v for p, v in pins["inputs"].items()))
        out["builds_as_pinned"] = (set(pb) == {"g75", *ARMS} and len(set(pb.values())) == len(pb)
                                   and pb["g75"] == CVA6_SHA and all(b[a]["sha256"] == pb[a] for a in pb))
        out["versions_as_pinned"] = s["versions"] == pins["versions"]
    return out


def score_parity_ok(d):
    return set(d) == set(ALL) and all(within(x, SCORE_PARITY["mlp" if n.startswith("mlp") else "other"])
                                      for n, x in d.items())


def score(cs, fitted):
    with threadpool_limits(limits=THREADS):
        return g110._score_cva6(cs, fitted, g110.FULL_ESTS)


def main(out, dry_check=False):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    try:
        os.mkdir(out)                             # one attempt per directory, even if it fails later
    except FileExistsError:
        raise SystemExit(f"{out} exists: one attempt per directory")
    t0 = time.time()
    start = inputs(dry_check)
    if None in start.values():
        raise SystemExit(f"missing inputs: {[p for p, v in start.items() if v is None]}")
    pins = load_pins()
    if pins is None and not dry_check:
        raise SystemExit(f"a gated run needs {PINS}")
    res = {"gate": "F55", "dry_check": dry_check, "builds": {}, "scored": {}, "units_sha256": {},
           "units_json_sha256": {}, "plumb_limit_K": check.PLUMB_K, "inputs_sha256_start": start,
           "pins_checked": pins is not None, "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
           "versions": versions()}

    cacti = json.load(open(os.path.join(ROOT, "gates/f55/dry/out/cacti.json")))["runs"]
    counts = {k: json.load(open(os.path.join(ROOT, f"gates/f55/dry/out/counts_{k}.json"))) for k in KERNELS}
    res["hygiene"] = hygiene(counts, cacti)
    pw = {k: dpower.window(counts[k], dpower.g75_total(int(k[1])), cacti) for k in KERNELS}
    manifest.write_json(pw, os.path.join(out, "power.json"))

    sha = {}

    def hashed(path):
        sha[rel(str(path))] = manifest.file_sha256(path)
        return path
    with threadpool_limits(limits=THREADS):       # G109 ran its whole build, this solve included, at 4 threads
        ctx = ac._g71_common(hashed)
    res["plumbing_max_dT_K"] = ctx["plumb"]
    g75_maps, g75_totals, g75_rel = ac.load_cva6_maps(hashed)
    box, pos = pmaps.read_locations(dmaps.LOC)
    maps, res["replacement"] = arm_maps(pw, box, pos, g75_totals)
    res["g75_map_parity_max_W"] = max(float(np.abs(maps["g75"][k] - g75_maps[k]).max()) for k in ac.CVA6_KERNELS)
    os.makedirs(os.path.join(out, "build"))
    sets = {}
    for tag, m in maps.items():
        src = g75_maps if tag == "g75" else m        # the G75 arm goes through G109's own maps, untouched
        with threadpool_limits(limits=THREADS):
            info = ac.build_cva6(os.path.join(out, "build", f"cva6_{tag}.npz"), ctx, src, g75_totals, g75_rel, sha)
        cs = CaseSet.load(os.path.join(out, "build", f"cva6_{tag}.npz"))
        res["builds"][tag] = {"sha256": info["sha256"], "cases": cs.N,
                              "all_test_unseen": bool((cs.split == "test").all() and (cs.tag == "unseen-design").all()),
                              "groups": sorted(set(map(str, cs.group))), "group_order": [str(g) for g in cs.group],
                              "peak_rise_K": info["peak_rise_K"]}
        sets[tag] = cs
        print(tag, json.dumps({k: v for k, v in res["builds"][tag].items() if k != "group_order"}), flush=True)
    res["g75_rebuild_parity"] = res["builds"]["g75"]["sha256"] == CVA6_SHA

    g71 = CaseSet.load(os.path.join(ROOT, G71))
    res["g71_sha256"] = g71.sha256()
    pre = prechecks(res, pins)
    failed = sorted(k for k, v in pre.items() if v is not True)
    if failed:                                    # nothing fitted or scored on a run that is already invalid
        res["aborted"] = f"prechecks failed: {failed}"
    else:
        with threadpool_limits(limits=THREADS):
            _, _, _, _, fitted = g110._score_seen(g71, g110.FULL_ESTS, split="test", return_fitted=True)
        res["threadpools_after_fit"] = [{k: p[k] for k in ("user_api", "internal_api", "num_threads")}
                                        for p in threadpool_info()]   # pools loaded lazily run at their default
        del g71
        os.makedirs(os.path.join(out, "units"))
        want = json.load(open(os.path.join(ROOT, G110_CVA6)))["estimators"]
        for tag, cs in sets.items():              # g75 first: its parity gates the CACTI arms
            if dry_check and tag != "g75":
                continue
            meta, per, groups, dies = score(cs, fitted)
            unit = os.path.join(out, "units", f"cva6_{tag}.npz")
            g110._save_unit(unit, per, groups, dies, meta)
            res["units_sha256"][tag] = manifest.file_sha256(unit)
            res["units_json_sha256"][tag] = manifest.file_sha256(unit[:-4] + ".json")
            res["scored"][tag] = meta["case_set"]
            print(tag, "scored", round(time.time() - t0, 1), "s", flush=True)
            if tag == "g75":
                res["g75_vs_g110_max_abs_diff"] = {
                    n: summary_diff(want.get(n, {}).get("summary", {}), meta["estimators"].get(n, {}).get("summary", {}))
                    for n in sorted(set(want) | set(meta["estimators"]))}
                res["g75_arrays_vs_g110_max_abs_diff"] = g75_array_diff(unit)
                if not (score_parity_ok(res["g75_vs_g110_max_abs_diff"])
                        and arrays_parity_ok(res["g75_arrays_vs_g110_max_abs_diff"])):
                    res["aborted"] = "G75 rebuild scores differ from G110's cva6 unit"
                    break

    end = inputs(dry_check)
    sha_end = {p: manifest.file_sha256(os.path.join(ROOT, p)) for p in sha}
    if end != start or sha_end != sha:
        raise SystemExit("inputs changed during the run (or a module loaded late); nothing recorded")
    res.update(prechecks=pre, inputs_sha256_end=end,
               g109_inputs_sha256=dict(sorted(sha.items())), wall_s=round(time.time() - t0, 1))
    manifest.write_json(g110._sanitise_json(res), os.path.join(out, "scores.json"))
    print("aborted:" if "aborted" in res else "done", res.get("aborted", ""), res["wall_s"], "s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], dry_check="--dry-check" in sys.argv[2:])
