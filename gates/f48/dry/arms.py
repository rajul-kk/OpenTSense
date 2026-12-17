"""F48 dry run: cross-corner sensor arms on G109 g71 train and cal rows; test rows are dropped at load.

Usage: python gates/f48/dry/arms.py [--seeds 3] [--profiles ihp_ring,asap7_ring] [--estimators a,b]
       [--out gates/f48/dry/out/arms.json]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from gates.g106 import run as g106_run
from gates.g110.run import MLP_SEEDS, PINNED_SHAS, SWEEP_ESTS
from opentsense.bench import readings
from opentsense.bench.batch import batch
from opentsense.bench.cases import CaseSet
from opentsense.estimate.sensor_circuit import CORNERS, read

PARENT = "gates/g109/runs/gated/g71.npz"
PER_CASE = ("T", "P", "readings", "split", "group", "tag", "tpu_workload")
DIE, METRIC = "bot", "rmse_K"


def load_rows():
    """The pinned G109 g71 parent with only its train and cal rows."""
    cs = CaseSet.load(ROOT / PARENT)
    if cs.sha256() != PINNED_SHAS[PARENT]:
        raise SystemExit(f"{PARENT} content SHA-256 {cs.sha256()} differs from the G110 pin")
    keep = np.flatnonzero(np.isin(cs.split, ("train", "cal")))
    return CaseSet({**cs.a, **{k: cs.a[k][keep] for k in PER_CASE}})


def rng(*key):
    return np.random.default_rng([int(k) for k in key])


def chip(p, corner, T, amb, key):
    """Readings above ambient of every row of T by one chip at `corner`, and its one-point trim offset at ambient."""
    y = read(p, corner, T, rng(*key, 0)) - amb
    off = float(np.mean(read(p, corner, np.full(T.shape[1], amb), rng(*key, 1)) - amb))
    return y, off


def run(cs, profiles, names, seeds):
    """Rows (profile, held-out corner, seed, arm, estimator, tag, value) of the bot-die cal RMSE statistic."""
    amb = readings.ambient_K(cs)
    T = readings._site_T(cs, cs.sensors, amb)
    tr, groups = cs.idx("train"), np.unique(cs.group[cs.idx("train")])
    profs, out, sigmas = g106_run.profiles(), [], []
    for pi, pname in enumerate(profiles):
        p = profs[pname]
        for seed in range(seeds):
            ests = tuple(MLP_SEEDS[seed % len(MLP_SEEDS)] if n == "mlp" else n for n in names)
            reads = {c: chip(p, c, T, amb, (seed, pi, ci)) for ci, c in enumerate(CORNERS)}
            for h in CORNERS:
                others = [c for c in CORNERS if c != h]
                half = rng(seed, pi, CORNERS.index(h), 9).permutation(groups)[: len(groups) // 2]
                first = np.isin(cs.group, half)[:, None]
                loco = np.where(first, reads[others[0]][0], reads[others[1]][0])
                trim = np.where(first, reads[others[0]][0] - reads[others[0]][1],
                                reads[others[1]][0] - reads[others[1]][1])
                score, score_trim = reads[h][0], reads[h][0] - reads[h][1]
                arms = {"matched": (reads[h][0], score), "loco": (loco, score), "loco_trim": (trim, score_trim)}
                arms.update({f"single_{c}": (reads[c][0], score) for c in others})
                for arm, (y_tr, y_sc) in arms.items():
                    sigma = float(np.sqrt(np.mean((y_tr[tr] - (T[tr] - amb)) ** 2)))
                    train = CaseSet({**cs.a, "readings": np.where(np.isin(np.arange(cs.N), tr)[:, None], y_tr, y_sc),
                                     "noise_K": sigma})
                    sigmas.append({"profile": pname, "seed": seed, "held_out": h, "arm": arm, "told_noise_K": sigma})
                    for r in batch(train, {arm: train}, ests, split="cal"):
                        if r[2] == DIE and r[4] == METRIC:
                            out.append({"profile": pname, "held_out": h, "seed": seed, "arm": arm,
                                        "estimator": "mlp" if r[3] in MLP_SEEDS else r[3], "tag": r[1],
                                        "value": r[5], "groups": r[7]})
    return out, sigmas


def summarise(rows):
    """Per (profile, held-out corner, arm, estimator, tag): seed mean and SD, and the seed-paired gap to matched."""
    key = lambda r: (r["profile"], r["held_out"], r["estimator"], r["tag"])
    matched = {key(r) + (r["seed"],): r["value"] for r in rows if r["arm"] == "matched"}
    cells = {}
    for r in rows:
        c = cells.setdefault(key(r) + (r["arm"],), {"v": [], "gap": []})
        c["v"].append(r["value"])
        c["gap"].append(r["value"] - matched[key(r) + (r["seed"],)])
    return [{"profile": k[0], "held_out": k[1], "estimator": k[2], "tag": k[3], "arm": k[4],
             "mean": float(np.mean(c["v"])), "sd": float(np.std(c["v"], ddof=1)) if len(c["v"]) > 1 else None,
             "gap_mean": float(np.mean(c["gap"])),
             "gap_sd": float(np.std(c["gap"], ddof=1)) if len(c["gap"]) > 1 else None, "n": len(c["v"])}
            for k, c in sorted(cells.items())]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--profiles", default="ihp_ring,asap7_ring")
    ap.add_argument("--estimators", default=",".join(SWEEP_ESTS))
    ap.add_argument("--out", default="gates/f48/dry/out/arms.json")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    cs = load_rows()
    rows, sigmas = run(cs, a.profiles.split(","), a.estimators.split(","), a.seeds)
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    rec = {"parent": PARENT, "parent_sha256": PINNED_SHAS[PARENT], "rows_used": "train+cal", "die": DIE,
           "metric": METRIC, "statistic": "mean_group_median on cal", "seeds": a.seeds,
           "estimators": a.estimators.split(","), "summary": summarise(rows), "told_noise": sigmas, "rows": rows,
           "wall_s": round(time.perf_counter() - t0, 1)}
    out.write_text(json.dumps(rec, indent=1), encoding="utf-8", newline="\n")
    print(f"wrote {a.out} ({len(rows)} rows, {rec['wall_s']} s)")


if __name__ == "__main__":
    main()
