"""F44 (G85) dry control 2: no sensors on the buried die (`nobur8`, G109's layout) at three bond tiers. Train only.

    python gates/f44/dry_nobur.py OUT_DIR [tier ...]      (default r13 r1p2 r0p3)

Each tier's case set gets G109's nobur8 sites and the same noise seed on every tier (`variants.variant_seed`), so
tiers stay paired. Fold seed 0 only. Writes `<OUT_DIR>/nobur.json` with each estimator's buried peak error per tier
and the paired `tier - r13` difference with its group-bootstrap 95% interval.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from gates.f44.dry_floor import BASE, NAMES, boot_ci, group_vec
from gates.g109.variants import (
    ideal_variant,
    nobur_sites,
    non_sensor_identical,
    variant_seed,
)
from gates.g110.dry.floor import FIELDS, oof
from opentsense.bench.cases import CaseSet

DIE = "bot"


def unit(tier, out):
    f = Path(out) / f"{tier}_nobur8_seed0.npz"
    if not f.exists():
        parent = CaseSet.load(HERE / "runs" / "cases" / f"{tier}.npz")
        child = ideal_variant(parent, nobur_sites(parent), variant_seed("g71", "nobur8"))
        if not non_sensor_identical(parent, child):
            raise RuntimeError(f"{tier}: nobur8 child differs from its parent beyond the sensors")
        per, _ = oof(child, NAMES, 0)
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **{f"{n}/{k}": v for n, m in per.items() for k, v in m.items()})
        os.replace(tmp, f)
        print(f"{tier} nobur8 done", flush=True)
    with np.load(f) as z:
        return {n: {k: z[f"{n}/{k}"] for k in FIELDS} for n in NAMES}


def main(out, tiers):
    os.makedirs(out, exist_ok=True)
    tiers = [BASE] + [t for t in tiers if t != BASE]
    base = CaseSet.load(HERE / "runs" / "cases" / f"{BASE}.npz")
    groups, i = base.group[base.idx("train")], list(base.dies).index(DIE)
    u = {t: unit(t, out) for t in tiers}
    res = {"die": DIE, "metric": "peak_err_K", "fold_seed": 0, "tiers": {}}
    for t in tiers:
        row = {}
        for n in NAMES:
            g = group_vec(u[t], n, "peak_err_K", i, groups)
            row[n] = {"score": float(g.mean())}
            if t != BASE:
                d = g - group_vec(u[BASE], n, "peak_err_K", i, groups)
                row[n].update(diff=float(d.mean()), ci95=boot_ci(d))
        res["tiers"][t] = row
    tmp = Path(out) / "nobur.json.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, allow_nan=False)
    os.replace(tmp, Path(out) / "nobur.json")
    print("wrote", Path(out) / "nobur.json", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or ["r13", "r1p2", "r0p3"])
