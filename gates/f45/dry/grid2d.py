"""F45 dry v4: leave-one-out calibration on the bond x HTC grid, g71 bot, train scored, cal = budget. Never held-out worlds."""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f45 import worlds
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY

NOMINAL = "r13_h1"
NAMES, DIE = ("field_model", "bayes_ref", "ridge_map"), 1      # g71 bot (buried)


def coords(name):
    r, h = worlds.WORLDS[name]
    return np.log(r), np.log(h)


def score(cs, idx, T, P):
    m = metrics.per_case(cs.T[idx], T, float(cs.cell_um), cs.P[idx], P)
    g = cs.group[idx]
    return {k: metrics.summary(m[k][:, DIE], g)["mean_group_median"] if P is not None or k == "peak_err_K" else None
            for k in ("peak_err_K", "pow_rel")} | {"per_group": {k: metrics.group_stats(m[k][:, DIE], g)[0]
                                                                 for k in ("peak_err_K", "pow_rel")}}


def shifted(pub, d):
    pub.readings = pub.readings - d
    return pub


def main(out):
    t0 = time.perf_counter()
    grid = {w: CaseSet.load(worlds.case_path(w)) for w in worlds.GRID}
    nom = grid[NOMINAL]
    tr, cal = nom.idx("train"), nom.idx("cal")
    assert "test" not in nom.split[np.r_[tr, cal]]
    for cs in grid.values():
        assert np.array_equal(cs.split, nom.split) and np.array_equal(cs.group, nom.group)
    y_sim = {w: g.readings[tr].astype(np.float64).mean(0) for w, g in grid.items()}
    fits = {w: {n: REGISTRY[n]().fit(g, tr) for n in NAMES} for w, g in grid.items()}
    print(f"fitted {len(fits)} worlds in {time.perf_counter() - t0:.0f} s", flush=True)
    c0 = np.array(coords(NOMINAL))
    res = {}
    for w, cs in grid.items():
        if w == NOMINAL:
            continue
        y_w = cs.readings[cal].astype(np.float64).mean(0)
        others = [t for t in grid if t != w]
        pick = min(others, key=lambda t: float(((y_sim[t] - y_w) ** 2).sum()))
        mirror = 2 * c0 - np.array(coords(pick))           # control: the pick reflected about nominal (absolute, L92)
        refl = min(others, key=lambda t: float(((np.array(coords(t)) - mirror) ** 2).sum()))
        res[w] = {"picked": pick, "reflected": refl}
        for n in NAMES:
            arms = {"uncalibrated": fits[NOMINAL][n].predict(cs.public(tr)),
                    "recentred": fits[NOMINAL][n].predict(shifted(cs.public(tr), y_w - y_sim[NOMINAL])),
                    "grid_calibrated": fits[pick][n].predict(cs.public(tr)),
                    "grid_plus_recentre": fits[pick][n].predict(shifted(cs.public(tr), y_w - y_sim[pick])),
                    "control_reflected": fits[refl][n].predict(shifted(cs.public(tr), y_w - y_sim[refl]))}
            arms["calibrated"] = {"T": arms["grid_calibrated"]["T"], "P": arms["grid_plus_recentre"].get("P")}
            res[w][n] = {a: score(cs, tr, o["T"], o.get("P")) for a, o in arms.items()}
        print(w, pick, refl, {n: {a: (round(s["peak_err_K"], 3), s["pow_rel"] and round(s["pow_rel"], 3))
                                  for a, s in res[w][n].items()} for n in ("ridge_map",)}, flush=True)
    res["inputs_sha256"] = {p: manifest.file_sha256(str(ROOT / p)) for p in
                            ["gates/f45/dry/grid2d.py", "gates/f45/worlds.py", "opentsense/bench/learned.py"]}
    res["case_sha256"] = {w: g.sha256() for w, g in grid.items()}
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
