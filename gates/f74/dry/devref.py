"""F74 matched development reference (decision D9): each development-tested g71 set, behind G109's g71 train rows and
read by the fresh tier's chip (7403) per profile, fitted on those train rows; per-group medians of the primary metrics.
With --leak, every set gets gates/f74/leak.py's leakage step and is checked against the leakage tier (D14).
Usage (from opentsense/): python gates/f74/dry/devref.py <out.json> [--profiles a,b] [--estimators a,b] [--leak]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gates.f74 import build, leak
from gates.f74.dry.floor import PRIMARY
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY
from opentsense.bench.readings import _site_T, ambient_K, read_chip
from opentsense.bench.score import score

BASE = "gates/g109/runs/gated/g71.npz"
SETS = {"g71_test": BASE, "g71_workload": "gates/f46/cases/v1/g71_workload.npz",
        "g71_hotspot": "gates/f46/cases/v1/g71_hotspot.npz"}


def test_only(cs):
    """The set cut to its test rows."""
    te = cs.idx("test")
    return CaseSet({k: v[te] if np.ndim(v) and v.shape[0] == cs.N and k != "R" else v for k, v in cs.a.items()})


def read_dev(cs0, prof, set_no):
    """read_chip's chip and train readings; the test rows re-read with noise from a stream of their own per set,
    so no two sets (nor the fresh file) share test-row noise draws."""
    cs, chip = read_chip(cs0, prof, build.CHIP_SEED)
    te, amb = cs.idx("test"), ambient_K(cs)
    y = cs.readings.copy()
    y[te] = chip.read(_site_T(cs, cs.sensors, amb)[te], np.random.default_rng((build.CHIP_SEED, set_no))) - amb
    return CaseSet({**cs.a, "readings": y})


def main(out, profiles, names, hot=False):
    base = CaseSet.load(BASE)
    res = {"chip_seed": build.CHIP_SEED, "base": BASE, "base_sha256": base.sha256(), "metrics": list(PRIMARY),
           "leak": hot, "sets": {}}
    cases = "gates/f74/cases_leak" if hot else "gates/f74/cases"
    for set_no, (label, path) in enumerate(SETS.items(), 1):
        src = CaseSet.load(path)
        cs0 = build.with_train(test_only(src), base)
        if hot:
            cs0 = leak.apply(cs0)
        for prof in profiles:
            t0 = time.perf_counter()
            cs = read_dev(cs0, prof, set_no)
            fresh = CaseSet.load(f"{cases}/fresh-workload_{prof}.npz")
            n = len(cs.idx("train"))
            if not (np.array_equal(cs.readings[:n], fresh.readings[fresh.idx("train")])
                    and np.array_equal(cs.noise_K, fresh.noise_K)):
                raise SystemExit(f"{label} {prof}: train readings or noise_K differ from fresh-workload's")
            _, per = score(cs, names, split="test", baseline=None, estimators={e: REGISTRY[e]() for e in names})
            g, bur = cs.group[cs.idx("test")], int(np.flatnonzero(cs.buried)[0])
            est = {}
            for e in names:
                est[e] = {}
                for k in PRIMARY:
                    med, _ = metrics.group_stats(per[e][k][:, bur], g)
                    est[e][k] = {str(q): float(v) for q, v in sorted(med.items())} or None
            res["sets"][f"{label}_{prof}"] = {"source": path, "source_sha256": src.sha256(), "n_test": int(len(g)),
                                             "estimators": est, "wall_s": round(time.perf_counter() - t0, 1)}
            manifest.write_json(res, out)
            print(label, prof, res["sets"][f"{label}_{prof}"]["wall_s"], "s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--profiles", default=",".join(build.PROFILES))
    ap.add_argument("--estimators", default=",".join(REGISTRY))
    ap.add_argument("--leak", action="store_true")
    a = ap.parse_args()
    main(a.out, a.profiles.split(","), a.estimators.split(","), a.leak)
