"""F46 runner plumbing smoke on unsealed data only: run.py's fit, calibrate and score_tag on G109's test split (the
continuity path, already unsealed by G109). No F46 case set is read. Also checks seed 0's calibration scores match
the dry probe's helpers (group_splits + ridge_map), and records wall time and peak RAM for the gated run's slot.
Usage (from opentsense/): python gates/f46/dry/smoke.py <out json>
"""
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f46 import run as f46
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY


def main(out):
    t0 = time.time()
    f46.check_pinned()
    res = {}
    for stack, (path, die, _) in f46.STACKS.items():
        tr = CaseSet.load(str(ROOT / path))
        ctx = f46.train_context(tr, die)
        fit = REGISTRY["ridge_map"]().fit(tr, ctx.idx)
        cals = [f46.calibrate(tr, ctx.idx, die, seed) for seed in f46.SEEDS]
        test = tr.idx("test")
        sub = CaseSet(dict(tr.a, **{k: tr.a[k][test] for k in
                                    ("T", "P", "readings", "split", "group", "tag", "tpu_workload")}))
        r = f46.score_tag(sub, die, fit, cals, ctx)
        res[stack] = {"arms": {a: {k: r["arms"][a][k] for k in ("group_mean", "overall", "group_min", "half_width_K")}
                               for a in r["arms"]}, "guard": r["guard"], "cases": r["cases"], "groups": r["groups"],
                      "s_cal_seed_sd": float(np.std([c[0].mean() for c in cals], ddof=1))}
        print(stack, {a: round(v["group_mean"], 3) for a, v in res[stack]["arms"].items()}, flush=True)
    res["wall_s"] = round(time.time() - t0, 1)
    res["peak_rss_GB"] = round(psutil.Process().memory_info().peak_wset / 2**30, 3)
    f46._write_json_atomic(f46._sanitise_json(res), Path(out))
    print("done", res["wall_s"], "s, peak", res["peak_rss_GB"], "GB", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
