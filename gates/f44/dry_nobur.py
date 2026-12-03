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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from gates.f44.dry_floor import BASE, NAMES, boot_ci, cv_unit, group_vec, load_paired
from gates.g109.variants import (
    ideal_variant,
    nobur_sites,
    non_sensor_identical,
    variant_seed,
)

DIE = "bot"


def nobur_child(tier, parent):
    child = ideal_variant(parent, nobur_sites(parent), variant_seed("g71", "nobur8"))
    if not non_sensor_identical(parent, child):
        raise RuntimeError(f"{tier}: nobur8 child differs from its parent beyond the sensors")
    return child


def main(out, tiers):
    os.makedirs(out, exist_ok=True)
    tiers = [BASE] + [t for t in tiers if t != BASE]
    children = {t: nobur_child(t, cs) for t, cs in load_paired(tiers).items()}   # paired parents, sensors-only edit
    base = children[BASE]
    groups, i = base.group[base.idx("train")], list(base.dies).index(DIE)
    u = {t: cv_unit(cs, Path(out) / f"{t}_nobur8_seed0.npz", 0) for t, cs in children.items()}
    res = {"die": DIE, "metric": "peak_err_K", "fold_seed": 0,
           "case_set_sha256": {t: cs.sha256() for t, cs in children.items()}, "tiers": {}}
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
