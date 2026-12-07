"""F56 dry: G110's v2 case sets with G96's glitch power added, scored on the cal split only (the test split is the
gated run's).

Glitch factors (G96's one delay-aware window per design, 32 x 32 tiles): factor = delay / zero on tiles carrying
>= 0.1% of the zero-delay power, the design's window total elsewhere.
  - TPU: G96's TPU window is G100's W1 on the same G99 layout (maps equal, corr 1.0), so the per-tile factor applies
    tile for tile to G100's W1-W3 maps; the TPU block budget grows by the W1 total factor.
  - Ibex: G96's Ibex window ran G99's ibex-1400 layout, the layout G109's CPU run (g81b/runs/g109-ibex-tt, built
    from G100's run) groups its 4 x 4 regions on (the two location files are identical), so G96's 32 x 32 tiles
    pool 8 x 8 into those regions exactly. Arm `total`: the CPU budget grows by Ibex's window total (cpu_scale),
    shape unchanged. Arm `regional`: also each region's toggles x its pooled factor (one window's pattern applied to
    every window).
Arms: `front` (G84's path, must rebuild G109's sha256s), `unit` (all factors 1 through F56's path: equal arrays),
`total`, `regional`. G84's make_cases runs unchanged; F56 gives it a factored TPU map file, a factored copy of the CPU
run (timelines only), cpu_scale, and the TPU budget (module constant, restored after).

Usage (repo root): python gates/f56/dry/glitch.py <out dir> [stack ...]
"""
import dataclasses
import importlib.util
import json
import os
import shutil
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.g110 import run as g110  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

_spec = importlib.util.spec_from_file_location("f56_make_cases", os.path.join(ROOT, "gates", "g84", "make_cases.py"))
make_cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_cases)

G96 = {d: os.path.join(ROOT, "gates", "g96", "runs", r, "maps.npz") for d, r in (("ibex", "ibex-1400-a1"), ("tpu", "tpu-800"))}
G109_CPU = os.path.join(ROOT, "gates", "g81b", "runs", "g109-ibex-tt")
PARENT_SHA = {"g71": "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f",
              "s2": "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32"}
MIN_SHARE = 0.001
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
METRICS = ("peak_err_K", "rmse_K", "pow_rel")


def factors(design):
    """(per-tile factor (32, 32), window total factor, 4 x 4 regional factor) from G96's maps."""
    z = np.load(G96[design])
    zero, delay = z["zero"], z["delay"]
    total = float(delay.sum() / zero.sum())
    big = zero >= MIN_SHARE * zero.sum()
    tile = np.where(big, delay / np.where(big, zero, 1.0), total)
    pool = lambda m: m.reshape(4, 8, 4, 8).sum((1, 3))   # noqa: E731  rows = y index from the lower edge, as G81b
    return tile, total, pool(delay) / pool(zero)


def tpu_maps(out, tile):
    """G100's TPU maps with each tile multiplied by `tile`; returns the file."""
    src = np.load(make_cases.spec_v2().tpu_maps_path)
    path = os.path.join(out, "tpu_maps.npz")
    np.savez(path, die_um=src["die_um"], **{w: src[w] * tile for w in make_cases.TPU_WORKLOADS})
    return path


def cpu_run(out, region):
    """A copy of G109's CPU run (result.json and every program's timeline.csv) with region r's toggles x region[r]."""
    dst = os.path.join(out, "cpu_run")
    os.makedirs(dst, exist_ok=True)
    shutil.copy(os.path.join(G109_CPU, "result.json"), dst)
    f = np.concatenate([[1.0], np.ravel(region)])            # column 0 is the cycle
    for p in json.load(open(os.path.join(G109_CPU, "result.json")))["programs"]:
        src = os.path.join(G109_CPU, p, "timeline.csv")
        if os.path.exists(src):
            os.makedirs(os.path.join(dst, p), exist_ok=True)
            np.savetxt(os.path.join(dst, p, "timeline.csv"), np.loadtxt(src, delimiter=",") * f, delimiter=",")
    return dst


def build(out, stack, tpu_path=None, cpu_dir=None, cpu_scale=1.0, tpu_scale=1.0):
    spec = dataclasses.replace(make_cases.spec_v2(cpu_dir or G109_CPU, stack), cpu_scale=cpu_scale,
                               **({"tpu_maps_path": tpu_path} if tpu_path else {}))
    saved = make_cases.TPU_BLOCK_W
    make_cases.TPU_BLOCK_W = saved * tpu_scale
    try:
        return make_cases.main(out, spec)
    finally:
        make_cases.TPU_BLOCK_W = saved


def score(path, stack):
    """G110's estimators fitted on train, scored on cal: mean group median per metric on the stack's logic die."""
    meta = g110._score_seen(CaseSet.load(path), NAMES, split="cal")[0]
    s = {n: meta["estimators"][n]["summary"][g110.PRIMARY_DIE[stack]]["all"] for n in NAMES}
    return {n: {m: (s[n].get(m) or {}).get("mean_group_median") for m in METRICS} for n in NAMES}


def main(out, stacks):
    (t_tile, t_total, _), (_, i_total, i_region) = factors("tpu"), factors("ibex")
    for a in ("front", "unit", "total", "regional"):
        os.makedirs(os.path.join(out, a), exist_ok=True)
    arms = {"front": {},
            "unit": {"tpu_path": tpu_maps(os.path.join(out, "unit"), np.ones((32, 32))),
                     "cpu_dir": cpu_run(os.path.join(out, "unit"), np.ones((4, 4)))},
            "total": {"tpu_path": tpu_maps(os.path.join(out, "total"), t_tile), "tpu_scale": t_total,
                      "cpu_scale": i_total},
            "regional": {"tpu_path": tpu_maps(os.path.join(out, "regional"), t_tile), "tpu_scale": t_total,
                         "cpu_scale": i_total, "cpu_dir": cpu_run(os.path.join(out, "regional"), i_region)}}
    res = {"factors": {"tpu_total": t_total, "ibex_total": i_total, "ibex_region": i_region.tolist(),
                       "tpu_tile_range": [float(t_tile.min()), float(t_tile.max())]}, "runs": {}}
    for stack in stacks:
        for arm, kw in arms.items():
            t0 = time.time()
            path = os.path.join(out, arm, f"v2-{stack}.npz")
            info = build(path, stack, **kw)
            r = {"sha256": info["sha256"], "build_s": round(time.time() - t0, 1)}
            if arm == "front":
                r["parity"] = info["sha256"] == PARENT_SHA[stack]
            if arm == "unit":
                a, b = CaseSet.load(path).a, CaseSet.load(os.path.join(out, "front", f"v2-{stack}.npz")).a
                r["equal_to_front"] = all(np.array_equal(a[k], b[k]) for k in ("T", "readings", "sensors", "split"))
            else:
                r["cal"] = score(path, stack)
            r["score_s"] = round(time.time() - t0 - r["build_s"], 1)
            res["runs"][f"{stack}/{arm}"] = r
            print(stack, arm, json.dumps(r), flush=True)
            json.dump(res, open(os.path.join(out, "glitch.json"), "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or ["g71", "s2"])
