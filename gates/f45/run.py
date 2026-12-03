"""F45 sealed run (registration.md): the registered blend vs baselines on the held-out worlds' test split, once."""
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f45 import calibrate, worlds
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY

NOMINAL, NAME, DIE, K = "r13_h1", "ridge_map", 1, 3.0
ICE = "ice_r13_h1"
PARAMETRIC = tuple(worlds.HELD_OUT)
FLOOR = {"pow_rel": 0.0038012896621976, "peak_err_K": 0.09533195737638088}   # dry/blend-v6b.json, max over dev worlds
INPUTS = ("gates/f45/run.py", "gates/f45/calibrate.py", "gates/f45/worlds.py", "gates/f45/cross_solver.py",
          "gates/f45/registration.md", "tests/test_f45_run.py", "opentsense/bench/learned.py",
          "opentsense/bench/metrics.py", "opentsense/bench/cases.py")
PINNED = {
    "r13_h0.7": "10d11d56077328faacdadc0d1b5525ac63cb7e19f901c4d561811d1b7c4b387b",
    "r13_h1": "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f",
    "r13_h1.4": "2dc6aaa24501b4c5233d3db21e90f6a95e4319fabe2e0a3953162517ecd2e214",
    "r10_h0.7": "1be2f43b5e52f999bac5107cbafc37616d67f4bf5eed727154d10f1b36b8cf88",
    "r10_h1": "2c8e9efa543360cfe8c741d090793264c20115fda24b7985c5a953025ec61ba9",
    "r10_h1.4": "4afd4dab359d5606a5ba47f5dedd43d9ffd8b54e45161eed5b46368809810a31",
    "r5_h0.7": "8f2b8bb50cfa9092ec84a28c35ad07e332ce6a780b8d61d11b654e816760d948",
    "r5_h1": "87cf634e6a86fea8a0df7d313e6f6a2a3e2a9f1e4eecb4a9675c62d6381191e6",
    "r5_h1.4": "468587335e0770676b215e0620988f90c658c17f68022fc01913b5c19e5fdb81",
    "r2p5_h0.7": "feba9a4185f8b68b1e3261db9f19b940e9a4d39324a496c1111aa2f928d4da42",
    "r2p5_h1": "83bc9dbb195330a0c455c606a65d7eec34d353ac97c7898a14d7b133d84580d8",
    "r2p5_h1.4": "1089dc9e09a60474eb302e06555e4d3835efebc12e3584060101ceb7ae23058d",
    "r1p2_h0.7": "14e8d313edcd10a92afcab6e183fe4a2a0804e4ee6a96ccc7d17932093954156",
    "r1p2_h1": "1c887b7331f50dcd2388c582ac4a7d1048882367b2e205295763d9ba4b88d88d",
    "r1p2_h1.4": "08c33d1640b4dbb35740cd35f17445a5fc0bc0cb7b0086e14257e3f9aa1188d4",
    "r0p3_h0.7": "777b30168645bfa94b9e0ac2d354c4b97d942fd94f6c4d1d8270eb7ad37f77b4",
    "r0p3_h1": "3a3b3b564f64721e20e8a567bc8fc043eef577e702514116ca253d4debb2efc0",
    "r0p3_h1.4": "70c144a9627f8221a8b0392c7872c1afe27ec686710928577afe498196457ab8",
    "x7_h0.85": "8435194cb816a71886ec76123a37c7c5f41c1bc7c685581ae0ddcb407cd5f879",
    "x3.5_h1.2": "de22ddece23f00d3f941e60803e39e1b5c1fe1bdf4573994fbfa7edbd8222abb",
    "x0.6_h0.8": "f24627c405c0c11a6bda4c92a142024085e7b7523794999d492a387d9142962c",
    ICE: "8b56dd8b3266063efa86f5421bb024506edd888649410e7809e9edd3d89b9d39",
}


def path(w):
    return os.path.join(ROOT, "gates/f45/runs/cases/ice_r13_h1.npz") if w == ICE else worlds.case_path(w)


def classify(b, f):
    """b: bootstrap_diff of arm - baseline (negative favours the arm); f: floor SD."""
    lo, hi = b["ci95"]
    return {"better": b["diff"] <= -K * f and hi < 0, "worse": b["diff"] >= K * f and lo > 0,
            "tie": abs(b["diff"]) < K * f, "non_inferior": hi < K * f}


def contrast(col, g, a, base, k):
    b = metrics.bootstrap_diff(col[a][k], col[base][k], g)
    return b | {"metric": k, "arm": a, "baseline": base, "floor_sd": FLOOR[k], "class": classify(b, FLOOR[k])}


def verdict(res):
    """Registration section 4: INCONCLUSIVE if any control fails to fail; PASS if the primary holds on every
    parametric world and is non-inferior on the 3D-ICE world; FAIL otherwise."""
    if not all(r["control"]["class"]["worse"] for r in res.values()):
        return "INCONCLUSIVE"
    ok = all(res[w]["primary"]["class"]["better"] for w in PARAMETRIC) and res[ICE]["primary"]["class"]["non_inferior"]
    return "PASS" if ok else "FAIL"


def main(out):
    t0 = time.perf_counter()
    started = os.path.join(out, "started.json")
    if os.path.exists(started):
        raise SystemExit(f"{started} exists: the sealed run happens once")
    inputs = {p: manifest.file_sha256(str(ROOT / p)) for p in INPUTS}
    os.makedirs(out, exist_ok=True)
    manifest.write_json({"inputs_sha256": inputs}, started)        # written before any test split is read
    cases = {w: CaseSet.load(path(w)) for w in PINNED}
    for w, cs in cases.items():
        if cs.sha256() != PINNED[w]:
            raise RuntimeError(f"{w}: case set sha {cs.sha256()} != pinned {PINNED[w]}")
        if not (np.array_equal(cs.split, cases[NOMINAL].split) and np.array_equal(cs.group, cases[NOMINAL].group)):
            raise RuntimeError(f"{w}: split or groups differ from {NOMINAL}")
    grid = {w: cases[w] for w in worlds.GRID}
    tr, cal, te = (cases[NOMINAL].idx(s) for s in ("train", "cal", "test"))
    fit = {w: REGISTRY[NAME]().fit(cs, tr) for w, cs in grid.items()}
    y_fit = {w: cs.readings[tr].astype(np.float64).mean(0) for w, cs in grid.items()}
    y_gcal = {w: cs.readings[cal].astype(np.float64).mean(0) for w, cs in grid.items()}
    g = cases[NOMINAL].group[te]
    res = {}
    for w in (*PARAMETRIC, ICE):
        cs = cases[w]
        y_w = cs.readings[cal].astype(np.float64).mean(0)
        lr, lh = calibrate.theta(y_gcal, y_w)
        wts = calibrate.weights(lr, lh)
        dist = {t: float(((y_fit[t] - y_w) ** 2).sum()) for t in grid}
        near = min(dist, key=dist.get)
        anti = max((t for t in dist if t not in (near, NOMINAL)), key=dist.get)
        arms = {"uncalibrated": fit[NOMINAL].predict(cs.public(te)),
                "recentred": fit[NOMINAL].predict(calibrate.shifted(cs.public(te), y_w - y_fit[NOMINAL])),
                "calibrated": calibrate.mix(fit, y_fit, wts, cs, te, y_w),
                "control": calibrate.mix(fit, y_fit, {anti: 1.0}, cs, te, y_w)}
        m = {a: metrics.per_case(cs.T[te], p["T"], float(cs.cell_um), cs.P[te], p.get("P")) for a, p in arms.items()}
        col = {a: {k: m[a][k][:, DIE] for k in ("pow_rel", "peak_err_K")} for a in arms}
        res[w] = {"theta": {"R": float(np.exp(lr)), "htc": float(np.exp(lh))}, "weights": wts, "nearest": near, "anti": anti,
                  "scores": {a: {k: metrics.summary(v, g)["mean_group_median"] for k, v in c.items()} for a, c in col.items()},
                  "primary": contrast(col, g, "calibrated", "recentred", "pow_rel"),
                  "peak": contrast(col, g, "calibrated", "uncalibrated", "peak_err_K"),
                  "control": contrast(col, g, "control", "calibrated", "pow_rel")}
        print(w, res[w]["theta"], {c: (round(res[w][c]["diff"], 4), [round(x, 4) for x in res[w][c]["ci95"]])
                                   for c in ("primary", "peak", "control")}, flush=True)
    result = {"verdict": verdict(res), "worlds": res, "floor": FLOOR, "k": K, "test_groups": sorted(set(g.tolist())),
              "case_sha256": PINNED, "wall_s": round(time.perf_counter() - t0, 1), "inputs_sha256": inputs}
    manifest.write_json(result, os.path.join(out, "result.json"))
    print("verdict", result["verdict"], f"{result['wall_s']} s")


if __name__ == "__main__":
    main(sys.argv[1])
