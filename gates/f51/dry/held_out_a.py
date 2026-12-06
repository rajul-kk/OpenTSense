"""F51 part (a) exploratory proxy (draft.md, "Part (a) exploratory proxy design" and its v3 correction): could
movement alone push the held-out source (F49's real DRAM traffic) outside the calibration spread (G109's S2)?
Spatial cooling per ordered pair; threshold = the program-weighted 0.90 quantile of the calibration pairs in the
threshold classes. Both builds hold the same cases (asserted), so each is scored on the same pooled pairs and the
excess is a paired per-program difference with a program bootstrap interval.
Train and cal cases only; fits and scores no estimator. Usage (from opentsense/): python gates/f51/dry/held_out_a.py <out.json>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f51.dry import movement as mv
from opentsense.bench.metrics import bootstrap_diff

Q = 0.90
NOISE_K = 0.1   # post hoc (29 Nov, after held_out_a.json): the sensor noise as a floor on the threshold
CAL, HELD = "s2", "s2_real"


def cooling(data, die, kind):
    """Spatial cooling of every ordered pair of one class on one die, with each pair's active program."""
    i, j = mv.pairs(data["group"], kind)
    st = mv.pair_stats(data["T"][:, data["dies"].index(die)], i, j, data["cell_um"])
    return st["cool_spatial_K"], mv.active_program(data["group"], i, j, kind)


def pooled(data, die, classes):
    parts = [cooling(data, die, k) for k in classes]
    return np.concatenate([v for v, _ in parts]), np.concatenate([p for _, p in parts])


def weighted_quantile(values, progs, q):
    """The q quantile with every program carrying equal total weight (the lowest value whose weight share >= q)."""
    _, inv, counts = np.unique(progs, return_inverse=True, return_counts=True)
    order = np.argsort(values, kind="stable")
    cum = np.cumsum(1.0 / counts[inv][order])
    k = np.searchsorted(cum / cum[-1], q - 1e-9)   # tolerance: cumsum drifts ~1e-12 below exact weight shares
    return float(values[order][min(k, len(values) - 1)])


def rates(values, progs, thr):
    """Share of each program's pairs above thr, as {program: rate}."""
    return {p: float((values[progs == p] > thr).mean()) for p in np.unique(progs)}


def compare(cal, held, die, thr_classes):
    """Threshold from `thr_classes` of the calibration; both builds scored on all pooled pairs and per class."""
    thr = weighted_quantile(*pooled(cal, die, thr_classes), Q)
    out = {"threshold_K": thr}
    for name, t in (("", thr), ("_above_noise", max(thr, NOISE_K))):
        h, c = rates(*pooled(held, die, mv.CLASSES), t), rates(*pooled(cal, die, mv.CLASSES), t)
        assert set(h) == set(c), "both builds need the same programs"
        progs = sorted(h)
        b = bootstrap_diff(np.array([h[p] for p in progs]), np.array([c[p] for p in progs]), np.array(progs))
        out.update({f"held_out{name}": float(np.mean(list(h.values()))),
                    f"calibration{name}": float(np.mean(list(c.values()))),
                    f"excess{name}": b["diff"], f"excess{name}_ci95": b["ci95"]})
    out["per_class"] = {k: {"held_out": float(np.mean(list(rates(*cooling(held, die, k), thr).values()))),
                            "calibration": float(np.mean(list(rates(*cooling(cal, die, k), thr).values())))}
                        for k in mv.CLASSES}
    return out


def main(out):
    t0 = time.perf_counter()
    cal, held = (mv.load_traincal(ROOT / mv.SETS[n]) for n in (CAL, HELD))
    assert cal["dies"] == held["dies"] and np.array_equal(cal["group"], held["group"]), "builds must hold the same cases"
    res = {"q": Q, "noise_K": NOISE_K, "calibration": mv.SETS[CAL], "held_out": mv.SETS[HELD], "exploratory": True,
           "rows": []}
    for die in cal["dies"]:
        for pool, classes in (("pooled", mv.CLASSES), ("static_only", ("within",))):
            res["rows"].append({"die": die, "threshold_from": pool, **compare(cal, held, die, classes)})
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    Path(out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("ok", len(res["rows"]), "rows", res["wall_s"], "s")


if __name__ == "__main__":
    main(sys.argv[1])
