"""G110 pseudo-unseen dry, g71 <-> S2 train/cal only. Usage: python gates/g110/dry/unseen_dry.py"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import psutil
from scipy.linalg import block_diag

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.g110 import unseen
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import FixedPrior

ELL_GRID = (0.05, 0.1, 0.2, 0.4, 0.8)
PRIMARY = {"g71": "bot", "s2": "base"}
DIRECTIONS = (("g71", "s2"), ("s2", "g71"))
OUT_JSON = Path(__file__).resolve().parent / "unseen-v2.json"


def _idx(cs, split):
    idx = cs.idx(split)
    assert "test" not in cs.split[idx]
    return idx


def main():
    t0 = time.perf_counter()
    sets = {s: CaseSet.load(ROOT / f"gates/g109/runs/gated/{s}.npz") for s in PRIMARY}
    tr = {s: _idx(sets[s], "train") for s in PRIMARY}
    cal = {s: _idx(sets[s], "cal") for s in PRIMARY}

    ell_scores = {}
    for ell in ELL_GRID:
        per_tgt = {}
        for tgt, die in PRIMARY.items():
            mu = unseen.nominal_bins(tgt)
            est = FixedPrior(f"matern_l{ell:g}", mu.ravel(), block_diag(*[unseen.matern_C(m, ell) for m in mu]))
            summ, _ = unseen.score_zero_train(sets[tgt], [est], tr[tgt])
            per_tgt[tgt] = summ[est.name][die]["all"]["peak_err_K"]["mean_group_median"]
        ell_scores[str(ell)] = {**per_tgt, "mean": float(np.mean(list(per_tgt.values())))}
    chosen_ell = min(ELL_GRID, key=lambda e: ell_scores[str(e)]["mean"])

    results = {}
    for src, tgt in DIRECTIONS:
        key = f"{src}->{tgt}"
        die = PRIMARY[tgt]
        ests = unseen.estimators_for(tgt, sets[tgt].dies, chosen_ell, src, sets[src], tr[src])
        results[key] = {}
        for split_name, idx in (("train", tr[tgt]), ("cal", cal[tgt])):
            summ, _ = unseen.score_zero_train(sets[tgt], ests, idx)
            for name, by_die in summ.items():
                m = by_die[die]["all"]
                results[key].setdefault(name, {})[split_name] = {
                    "peak_err_K": m["peak_err_K"]["mean_group_median"],
                    "pow_rel": m["pow_rel"]["mean_group_median"],
                }

    sanity = {}
    for s in PRIMARY:
        nom = unseen.nominal_bins(s).sum(1)
        mean_p = sets[s].P[tr[s]].mean(0).sum(1)
        sanity[s] = {
            str(d): {"nominal_W": float(nom[i]), "train_mean_W": float(mean_p[i]), "ratio": float(nom[i] / mean_p[i])}
            for i, d in enumerate(sets[s].dies)
        }

    tracked = [
        "opentsense/bench/learned.py",
        "gates/g110/unseen.py",
        "gates/g110/dry/unseen_dry.py",
        "gates/g109/runs/gated/g71.npz",
        "gates/g109/runs/gated/s2.npz",
        *unseen.input_paths("g71"),
        *unseen.input_paths("s2"),
    ]
    out = {
        "ell_grid": list(ELL_GRID),
        "ell_train_peak_K": ell_scores,
        "chosen_ell": chosen_ell,
        "results": results,
        "sanity_totals_W": sanity,
        "inputs_sha256": {p: manifest.file_sha256(str(ROOT / p)) for p in sorted(set(tracked))},
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_GB": round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e9, 3),
    }
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1, allow_nan=False)
        fh.write("\n")
    print(f"chosen_ell={chosen_ell}  wall_s={out['wall_s']}  peak_rss_GB={out['peak_rss_GB']}")
    for dkey, by_est in results.items():
        for name, sp in by_est.items():
            tr_m, ca_m = sp["train"], sp["cal"]
            print(f"{dkey:8s} {name:18s} train: {tr_m['peak_err_K']:.3f} K / {tr_m['pow_rel']:.3f}   "
                  f"cal: {ca_m['peak_err_K']:.3f} K / {ca_m['pow_rel']:.3f}")


if __name__ == "__main__":
    main()
