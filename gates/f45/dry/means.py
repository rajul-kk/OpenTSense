"""F45 dry v6a: means-only identifiability on the grid. No fits, train/cal readings only, never held-out worlds.

(1) Per left-out world: fit a quadratic surface in (log R'', log HTC) to the other worlds' train-mean readings, find the
(R'', HTC) whose surface best matches the world's cal mean, and report it against the truth. (2) In nominal: the
cal-mean vs train-mean gap (workload mix) against the r13_h1 - r10_h1 train-mean gap (the smallest bond step)."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f45 import worlds
from opentsense import manifest
from opentsense.bench.cases import CaseSet


def feats(x, y):
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)


def main(out):
    grid = {w: CaseSet.load(worlds.case_path(w)) for w in worlds.GRID}
    nom = grid["r13_h1"]
    tr, cal = nom.idx("train"), nom.idx("cal")
    y_tr = {w: cs.readings[tr].astype(np.float64).mean(0) for w, cs in grid.items()}
    y_cal = {w: cs.readings[cal].astype(np.float64).mean(0) for w, cs in grid.items()}
    lc = {w: np.log(worlds.GRID[w]) for w in grid}
    gx, gy = np.meshgrid(np.linspace(np.log(0.3), np.log(13.4), 201), np.linspace(np.log(0.7), np.log(1.4), 141))
    res = {"recover": {}}
    for w in grid:
        others = [t for t in grid if t != w]
        X = feats(*np.array([lc[t] for t in others]).T)
        coef = np.linalg.lstsq(X, np.array([y_tr[t] for t in others]), rcond=None)[0]
        surf = feats(gx.ravel(), gy.ravel()) @ coef
        fit_rms = float(np.sqrt(((X @ coef - np.array([y_tr[t] for t in others])) ** 2).mean()))
        for tag, y in (("cal", y_cal[w]), ("train", y_tr[w])):
            i = int(((surf - y) ** 2).sum(1).argmin())
            res["recover"].setdefault(w, {"fit_rms_K": fit_rms})[tag] = {
                "R": round(float(np.exp(gx.ravel()[i])), 2), "htc": round(float(np.exp(gy.ravel()[i])), 3)}
        r = res["recover"][w]
        print(w, worlds.GRID[w], "cal->", (r["cal"]["R"], r["cal"]["htc"]), "train->", (r["train"]["R"], r["train"]["htc"]),
              f"fit rms {fit_rms:.3f} K", flush=True)
    gap = lambda a, b: float(np.linalg.norm(a - b))
    res["nominal_cal_vs_train_K"] = gap(y_cal["r13_h1"], y_tr["r13_h1"])
    res["r13_vs_r10_train_K"] = gap(y_tr["r13_h1"], y_tr["r10_h1"])
    res["r13_vs_r10_cal_K"] = gap(y_cal["r13_h1"], y_cal["r10_h1"])
    res["shift_gap_cal_minus_train"] = {w: gap(y_cal[w] - y_tr[w], y_cal["r13_h1"] - y_tr["r13_h1"]) for w in grid}
    print({k: v for k, v in res.items() if k.endswith("_K")}, flush=True)
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in ["gates/f45/dry/means.py", "gates/f45/worlds.py"]}
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
