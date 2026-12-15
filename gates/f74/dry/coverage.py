"""F74 dry coverage floor: F46's nested grouped-OOF conformal probe (ridge_map, buried max-over-map score) on each
fresh file's train rows only (the file is hashed whole, then cut to its train rows); per arm, the mean and SD over seeds of the group-mean coverage.
Usage (from opentsense/): python gates/f74/dry/coverage.py <out.json> <cases.npz ...>
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gates.f46.dry import probe
from opentsense import manifest
from opentsense.bench.cases import CaseSet


# F74 has 12 train groups, not F46's 16: 4 outer folds leave 9 calibration groups, where the DWR level (k+1)(1-a)/k
# reaches 1.0 (the sample maximum); 6 folds leave 10 (level 0.99).
probe.N_FOLDS = 6


def main(out, files):
    res = {"alpha": probe.ALPHA, "n_folds": probe.N_FOLDS, "seeds": list(probe.SEEDS), "files": {}}
    for path in files:
        t0 = time.perf_counter()
        cs = CaseSet.load(path)
        sha, tr = cs.sha256(), cs.idx("train")
        cs = CaseSet({k: v[tr] if np.ndim(v) and v.shape[0] == cs.N and k != "R" else v for k, v in cs.a.items()})
        tc = cs.idx("train")
        bur = int(np.flatnonzero(cs.buried)[0])
        runs = [probe._nested_oof_seed(cs, tc, bur, s) for s in probe.SEEDS]
        arms = {}
        for a in ("dwr_pool", "ctrl_median"):
            v = [r["arms"][a]["coverage_group_mean"] for r in runs]
            w = [r["arms"][a]["half_width_K"] for r in runs]
            arms[a] = {"per_seed": v, "mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1)),
                       "half_width_K": float(np.mean(w))}
        res["files"][Path(path).name] = {"sha256": sha, "n_train": int(len(tc)),
                                         "groups": int(len(np.unique(cs.group[tc]))), "arms": arms,
                                         "wall_s": round(time.perf_counter() - t0, 1)}
        manifest.write_json(res, out)
        print(Path(path).name, res["files"][Path(path).name]["wall_s"], "s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
