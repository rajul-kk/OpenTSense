"""F56 gated run (registration.md): G110's estimators on G109's v2 case sets rebuilt with G96's glitch power.

For each stack (g71, s2) the dry script's builder (`dry/glitch.py`, G84's make_cases unchanged) makes four arms:
`front` (must rebuild G109's sha256), `unit` (every factor 1 through F56's path: every array equal to front), `total`
and `regional` (gated). G110's full estimator set is fitted on each arm's train split and scored once on its test
split (front, total, regional); front must reproduce G110's recorded test summaries. Builder invariants (power
ratios, orientation, provenance) are recorded for evaluate.py. Writes <out>/scores.json and <out>/units/*.npz (G110's
unit format); case sets are built under <out>/build.

`--dry-check` scores the cal split instead (runner check only; front cannot match G110's test record then).

Usage (repo root): python gates/f56/run.py <out dir> [--dry-check]
"""
import json
import os
import sys
import time

import numpy as np
from threadpoolctl import threadpool_limits

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f56.dry import glitch  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.power import maps  # noqa: E402

mc = glitch.make_cases
STACKS, ARMS, SCORED = ("g71", "s2"), ("front", "unit", "total", "regional"), ("front", "total", "regional")
DARK_W = {"g71": 0.4, "s2": 0.0}                     # dark power on the logic die outside the CPU block (G84)
LOC = ("gates/g96/runs/ibex-1400-a1/power/loc.csv", "gates/g100/runs/ibex-1400/power/ibex_loc.csv")
REC = "gates/g110/record/gated/result.json"
SCORE_THREADS = 4       # G110 scored with OMP_NUM_THREADS=4; builds keep the default thread count, as G109's (with 4
                        # BLAS threads G84's readings differ by 5e-14 and miss G109's sha256: runner check, 30 Nov)


def rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def own():
    """F56's files and the data its checks read; every file G84's builds read is pinned from their own inventory."""
    return sorted({"gates/f56/run.py", "gates/f56/evaluate.py", "gates/f56/registration.md", "gates/f56/dry/glitch.py",
                   "gates/g84/make_cases.py", rel(mc.G84_SPLIT), "gates/g110/run.py", REC, *LOC,
                   *(rel(p) for p in glitch.G96.values()), rel(mc.spec_v2().tpu_maps_path)})


def leaves(x, pre=""):
    """{dotted key: leaf} for every number or None in a nested summary (None kept, so missing metrics must match)."""
    if isinstance(x, dict):
        return {k: v for kk, vv in x.items() for k, v in leaves(vv, f"{pre}{kk}.").items()}
    return {pre[:-1]: x} if x is None or (isinstance(x, (int, float)) and not isinstance(x, bool)) else {}


def summary_diff(a, b):
    """Largest abs difference over identical leaf sets (None only against None); inf otherwise or if not finite."""
    x, y = leaves(a), leaves(b)
    if not x or set(x) != set(y):
        return float("inf")
    d = [0.0 if x[k] is None and y[k] is None else float("inf") if x[k] is None or y[k] is None
         else abs(float(x[k]) - float(y[k])) for k in x]
    return max(d) if all(np.isfinite(d)) else float("inf")


def inputs():
    """sha256 of own() and every loaded repo module."""
    mods = {rel(m.__file__) for m in list(sys.modules.values())
            if getattr(m, "__file__", None) and os.path.abspath(m.__file__).startswith(ROOT + os.sep)}
    return {p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
            for p in sorted(mods | set(own()))}


def orientation():
    """Per placed Ibex instance: G96's 32 x 32 tile pooled 8 x 8 equals G81b's 4 x 4 region (same formula and box)."""
    box, pos = maps.read_locations(os.path.join(ROOT, LOC[0]))
    bad = sum(tuple(i // 8 for i in maps.tile_index(xy, box, (32, 32))) != maps.tile_index(xy, box, (4, 4))
              for xy in pos.values())
    return {"instances": len(pos), "mismatches": int(bad)}


def invariants(stack, a, f, t_total, i_total):
    """Builder checks of arm `a` against `front` `f` (CaseSets)."""
    di = list(f.dies).index(g110.PRIMARY_DIE[stack])
    same = [k for k in f.a if k not in ("T", "readings", "P") and not np.array_equal(a.a[k], f.a[k])]
    d = DARK_W[stack] * len(f.P)
    r = {"non_power_arrays_differing": same, "P_nonnegative": bool((a.P >= 0).all()),
         "cpu_block_ratio": float((a.P[:, di].sum() - d) / (f.P[:, di].sum() - d)), "cpu_scale": i_total}
    if stack == "g71":
        k, ti = f.a["tpu_workload"] == "W1", list(f.dies).index("top")
        r.update(w1_block_ratio=float((a.P[k, ti].sum() - 0.4 * k.sum()) / (f.P[k, ti].sum() - 0.4 * k.sum())),
                 tpu_total=t_total)
    return r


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
    (t_tile, t_total, _), (_, i_total, i_region) = glitch.factors("tpu"), glitch.factors("ibex")
    zero = np.load(glitch.G96["tpu"])["zero"]
    res = {"gate": "F56", "dry_check": dry_check, "split": split, "orientation": orientation(),
           "loc_files_identical": manifest.file_sha256(os.path.join(ROOT, LOC[0])) == manifest.file_sha256(os.path.join(ROOT, LOC[1])),
           "g96_tpu_vs_g100_w1_corr": float(np.corrcoef(zero.ravel(), np.load(mc.spec_v2().tpu_maps_path)["W1"].ravel())[0, 1]),
           "factors": {"tpu_total": t_total, "ibex_total": i_total, "ibex_region": i_region.tolist(),
                       "tpu_tile": t_tile.tolist(), "tpu_fallback_tiles": int((zero < glitch.MIN_SHARE * zero.sum()).sum())},
           "builds": {}, "scored": {}, "front_vs_g110_max_abs_diff": {}}
    b = os.path.join(out, "build")
    kw = {"front": {},
          "unit": {"tpu_path": glitch.tpu_maps(_mk(b, "unit"), np.ones((32, 32))), "cpu_dir": glitch.cpu_run(_mk(b, "unit"), np.ones((4, 4)))},
          "total": {"tpu_path": glitch.tpu_maps(_mk(b, "total"), t_tile), "tpu_scale": t_total, "cpu_scale": i_total},
          "regional": {"tpu_path": glitch.tpu_maps(_mk(b, "regional"), t_tile), "tpu_scale": t_total, "cpu_scale": i_total,
                       "cpu_dir": glitch.cpu_run(_mk(b, "regional"), i_region)}}
    rec = json.load(open(os.path.join(ROOT, REC)))["primary"]
    os.makedirs(os.path.join(out, "units"))
    g84_inputs = {}                                   # {repo path: sha256 when G84 read it}, outside the run dir
    for stack in STACKS:
        cs = {}
        for arm in ARMS:
            path = os.path.join(b, arm, f"v2-{stack}.npz")
            tpu_w = mc.TPU_BLOCK_W
            info = glitch.build(path, stack, **kw[arm])
            cs[arm] = CaseSet.load(path)
            g84_inputs.update({k: v for k, v in info["inputs_sha256"].items() if not k.startswith(rel(out) + "/")})
            r = {"sha256": info["sha256"], "plumbing_max_dT_K": max(info["plumbing_max_dT_K"].values()),
                 "tpu_block_w_restored": mc.TPU_BLOCK_W == tpu_w}
            if arm == "front":
                r["parity"] = info["sha256"] == glitch.PARENT_SHA[stack]
            elif arm == "unit":
                r["all_arrays_equal_front"] = sorted(cs[arm].a) == sorted(cs["front"].a) and all(
                    np.array_equal(cs[arm].a[k], cs["front"].a[k]) for k in cs["front"].a)
            else:
                r.update(invariants(stack, cs[arm], cs["front"], t_total, i_total))
            res["builds"][f"{stack}/{arm}"] = r
            print(stack, arm, json.dumps(r), flush=True)
        del cs["unit"]
        for arm in SCORED:
            with threadpool_limits(limits=SCORE_THREADS):
                meta, per, groups, dies = g110._score_seen(cs[arm], g110.FULL_ESTS, split=split)
            g110._save_unit(os.path.join(out, "units", f"{stack}_{arm}.npz"), per, groups, dies, meta)
            res["scored"][f"{stack}/{arm}"] = meta["case_set"]
            if arm == "front":
                want = rec[f"{stack}_ideal"]["estimators"]
                for n in sorted(set(want) | set(meta["estimators"])):
                    res["front_vs_g110_max_abs_diff"][f"{stack}/{n}"] = summary_diff(
                        want.get(n, {}).get("summary", {}), meta["estimators"].get(n, {}).get("summary", {}))
            print(stack, arm, "scored", round(time.time() - t0, 1), "s", flush=True)
        del cs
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


def _mk(*p):
    os.makedirs(os.path.join(*p), exist_ok=True)
    return os.path.join(*p)


if __name__ == "__main__":
    main(sys.argv[1], "--dry-check" in sys.argv[2:])
