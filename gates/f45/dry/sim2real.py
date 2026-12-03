"""F45 dry probe: sim-to-real cost of a wrong bond on g71 (F44 tiers), train/cal only. Usage: python sim2real.py OUT.json"""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY

CASES = ROOT / "gates/f44/runs/cases"
NOMINAL, WORLDS = "r13", ("r10", "r5", "r2p5", "r1p2", "r0p3")
NAMES, DIE = ("field_model", "bayes_ref", "ridge_map"), 1      # g71 bot (buried)


def score(cs, idx, out):
    m = metrics.per_case(cs.T[idx], out["T"], float(cs.cell_um), cs.P[idx], out.get("P"))
    g = cs.group[idx]
    return {k: metrics.summary(m[k][:, DIE], g)["mean_group_median"] if np.isfinite(m[k][:, DIE]).any() else None
            for k in ("peak_err_K", "pow_rel")}


def main(out):
    t0 = time.perf_counter()
    nom = CaseSet.load(CASES / f"{NOMINAL}.npz")
    tr, cal = nom.idx("train"), nom.idx("cal")
    assert "test" not in nom.split[np.r_[tr, cal]]
    fitted = {n: REGISTRY[n]().fit(nom, tr) for n in NAMES}
    y_nom = nom.readings[tr].astype(np.float64).mean(0)
    grid = {t: CaseSet.load(CASES / f"{t}.npz") for t in (NOMINAL, *WORLDS)}
    y_sim = {t: g.readings[tr].astype(np.float64).mean(0) for t, g in grid.items()}
    grid_fit = {t: {n: REGISTRY[n]().fit(g, tr) for n in NAMES} for t, g in grid.items()}
    res = {}
    for w in WORLDS:
        cs = grid[w]
        assert np.array_equal(cs.split, nom.split) and np.array_equal(cs.group, nom.group)
        pub = cs.public(tr)
        shift = cs.readings[cal].astype(np.float64).mean(0) - y_nom      # calibration budget: the world's cal readings only
        rec = cs.public(tr)
        rec.readings = pub.readings - shift
        y_w = cs.readings[cal].astype(np.float64).mean(0)
        # calibration: the grid world (w itself left out, so off-grid) whose simulated mean readings match w's cal mean
        pick = min((t for t in grid if t != w), key=lambda t: float(((y_sim[t] - y_w) ** 2).sum()))
        res[w] = {"picked": pick}
        residual = cs.public(tr)
        residual.readings = pub.readings - (y_w - y_sim[pick])     # the discrepancy left after the parameter fit
        for n, e in fitted.items():
            oracle = REGISTRY[n]().fit(cs, cal)          # in-world fit on cal (80 cases): what known-world data buys
            res[w][n] = {"uncalibrated": score(cs, tr, e.predict(pub)),
                         "recentred": score(cs, tr, e.predict(rec)),
                         "grid_calibrated": score(cs, tr, grid_fit[pick][n].predict(pub)),
                         "grid_plus_recentre": score(cs, tr, grid_fit[pick][n].predict(residual)),
                         "in_world_cal_fit": score(cs, tr, oracle.predict(pub))}
        res[w]["mean_reading_shift_K"] = float(np.abs(shift).mean())
        print(w, json.dumps(res[w]), flush=True)
    res["nominal_on_itself"] = {n: score(nom, cal, e.predict(nom.public(cal))) for n, e in fitted.items()}
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in
                            ["gates/f45/dry/sim2real.py", "opentsense/bench/learned.py"]
                            + [f"gates/f44/runs/cases/{t}.npz" for t in (NOMINAL, *WORLDS)]}
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
