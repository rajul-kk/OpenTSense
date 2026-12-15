"""F74 development-against-development check (D9): the non-inferiority test with G109's 4 g71 test programs against
F46's 5, both ways, per profile, estimator and metric, at the D11 margin; shows whether the bar can pass with no true gap.
Usage (from opentsense/): python gates/f74/dry/aa.py <devref.json> <floor_a.json> <floor_b.json> <out.json>
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from opentsense import manifest

MARGIN = {"peak_err_K": 0.40, "pow_rel": 0.06}     # D11 minimums; 3x the cell floor SD where larger
EXCLUDED = {"average", "inverted", "ridge_map_a10000"}
N_BOOT, SEED = 10_000, 0


def upper90(a, b, rng):
    """Upper end of the two-sided 90% group-bootstrap interval of mean(a) - mean(b), groups resampled per side."""
    a, b = np.asarray(a), np.asarray(b)
    d = a[rng.integers(0, len(a), (N_BOOT, len(a)))].mean(1) - b[rng.integers(0, len(b), (N_BOOT, len(b)))].mean(1)
    return float(np.percentile(d, 95)), float(a.mean() - b.mean())


def main(devref, floors, out):
    ref = json.loads(Path(devref).read_text())
    sd = {}
    for f in floors:
        for name, v in json.loads(Path(f).read_text())["files"].items():
            if name.startswith("fresh-workload_"):
                prof = name[len("fresh-workload_"):-4]
                for e, m in v["estimators"].items():
                    for k, x in m.items():
                        sd[(prof, e, k)] = max(sd.get((prof, e, k), 0.0), x["floor_sd"] or 0.0)
    rng = np.random.default_rng(SEED)
    rows = []
    for key, s in ref["sets"].items():
        if not key.startswith("g71_test_"):
            continue
        prof = key[len("g71_test_"):]
        other = ref["sets"][f"g71_workload_{prof}"]["estimators"]
        for e, m in s["estimators"].items():
            if e in EXCLUDED:
                continue
            for k, g in m.items():
                if not g or not other[e][k]:
                    continue
                margin = max(MARGIN[k], 3 * sd.get((prof, e, k), 0.0))
                a, b = list(g.values()), list(other[e][k].values())
                for label, x, y in (("4_vs_5", a, b), ("5_vs_4", b, a)):
                    up, diff = upper90(x, y, rng)
                    rows.append({"profile": prof, "estimator": e, "metric": k, "order": label, "diff": diff,
                                 "upper90": up, "margin": margin, "pass": up < margin})
    fails = [r for r in rows if not r["pass"]]
    res = {"n_boot": N_BOOT, "seed": SEED, "cells": len(rows), "fails": len(fails),
           "fails_by_metric": {k: sum(r["metric"] == k for r in fails) for k in MARGIN}, "rows": rows}
    manifest.write_json(res, out)
    print(f"{len(fails)} of {len(rows)} cells fail", res["fails_by_metric"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:4], sys.argv[4])
