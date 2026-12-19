"""F48 gated runner and evaluator: cross-corner sensors on G109 g71 train and test splits.

Reuses gates/f48/dry/arms.py chip/arm logic with registered seed 48 on split='test', evaluates Bar 1 (ss, ff) and
Bar 2 (tt, ss, ff) on ihp_ring, and reports asap7_ring and loco_trim.
Usage: python gates/f48/run.py [--out gates/f48/record/v1/result.json]
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from gates.f48.dry import arms as dry_arms
from gates.f48.dry.bars import LEARNED
from gates.g106 import run as g106_run
from gates.g110.run import MLP_SEEDS, PINNED_SHAS, SWEEP_ESTS
from opentsense.bench import readings
from opentsense.bench.batch import batch
from opentsense.bench.cases import CaseSet
from opentsense.estimate.sensor_circuit import CORNERS

REGISTERED_SEED = 48
PROFILES = ("ihp_ring", "asap7_ring")
BAR1_CORNERS = ("ss", "ff")
BAR2_CORNERS = ("tt", "ss", "ff")
BAR2_MAX_K = 0.25


def load_train_test():
    """Load pinned G109 g71 parent keeping train and test rows only."""
    cs = CaseSet.load(ROOT / dry_arms.PARENT)
    if cs.sha256() != PINNED_SHAS[dry_arms.PARENT]:
        raise SystemExit(f"{dry_arms.PARENT} content SHA-256 {cs.sha256()} differs from G110 pin")
    keep = np.flatnonzero(np.isin(cs.split, ("train", "test")))
    return CaseSet({**cs.a, **{k: cs.a[k][keep] for k in dry_arms.PER_CASE}})


def run_seed(cs, profiles, names, seed):
    """Run all arms on split='test' for a single registered seed."""
    amb = readings.ambient_K(cs)
    T = readings._site_T(cs, cs.sensors, amb)
    tr, groups = cs.idx("train"), np.unique(cs.group[cs.idx("train")])
    profs, out, sigmas = g106_run.profiles(), [], []
    ests = tuple(MLP_SEEDS[seed % len(MLP_SEEDS)] if n == "mlp" else n for n in names)
    for pi, pname in enumerate(profiles):
        p = profs[pname]
        reads = {c: dry_arms.chip(p, c, T, amb, (seed, pi, ci)) for ci, c in enumerate(CORNERS)}
        for h in CORNERS:
            others = [c for c in CORNERS if c != h]
            half = dry_arms.rng(seed, pi, CORNERS.index(h), 9).permutation(groups)[: len(groups) // 2]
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
                for r in batch(train, {arm: train}, ests, split="test"):
                    if r[2] == dry_arms.DIE and r[4] == dry_arms.METRIC:
                        out.append({"profile": pname, "held_out": h, "seed": seed, "arm": arm,
                                    "estimator": "mlp" if r[3] in MLP_SEEDS else r[3], "tag": r[1],
                                    "value": float(r[5]), "groups": int(r[7])})
    return out, sigmas


def evaluate(rows):
    """Score F48 Bar 1 (ss, ff) and Bar 2 (tt, ss, ff) on ihp_ring tag='all'."""
    invalid = []
    v = {}
    for r in rows:
        if r.get("tag") != "all":
            continue
        val = r.get("value")
        if val is None or not math.isfinite(val):
            invalid.append(f"non-finite value in {r.get('profile')}/{r.get('held_out')}/{r.get('arm')}/{r.get('estimator')}")
        v[(r["profile"], r["held_out"], r["arm"], r["estimator"])] = val

    bar1, bar2 = {}, {}
    for h in CORNERS:
        needed = [("ihp_ring", h, "loco", e) for e in (*LEARNED, "field_model")] + [("ihp_ring", h, "matched", e) for e in LEARNED]
        missing = [k for k in needed if k not in v]
        if missing:
            invalid.append(f"missing ihp_ring/{h}: {missing}")
            continue
        loco_best = min(v[("ihp_ring", h, "loco", e)] for e in LEARNED)
        matched_best = min(v[("ihp_ring", h, "matched", e)] for e in LEARNED)
        loco_field = v[("ihp_ring", h, "loco", "field_model")]
        g1 = loco_best - loco_field
        g2 = loco_best - matched_best
        bar1[h] = {"gap_K": round(g1, 6), "gated": h in BAR1_CORNERS, "pass": (g1 < 0.0) if h in BAR1_CORNERS else None}
        bar2[h] = {"gap_K": round(g2, 6), "gated": True, "pass": g2 <= BAR2_MAX_K}

    if invalid:
        b1_verdict = "INVALID"
        b2_verdicts = {h: "INVALID" for h in BAR2_CORNERS}
    else:
        b1_verdict = "PASS" if all(bar1[h]["pass"] for h in BAR1_CORNERS) else "FAIL"
        b2_verdicts = {h: ("PASS" if bar2[h]["pass"] else "FAIL") for h in BAR2_CORNERS}
    return {
        "gate": "F48",
        "primary_profile": "ihp_ring",
        "bar1_verdict": b1_verdict,
        "bar2_verdicts": b2_verdicts,
        "bar1": bar1,
        "bar2": bar2,
        "invalid_reasons": invalid,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=REGISTERED_SEED)
    ap.add_argument("--profiles", default=",".join(PROFILES))
    ap.add_argument("--out", default="gates/f48/record/v1/result.json")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    cs = load_train_test()
    rows, sigmas = run_seed(cs, a.profiles.split(","), list(SWEEP_ESTS), a.seed)
    verdict = evaluate(rows)
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "parent": dry_arms.PARENT,
        "parent_sha256": PINNED_SHAS[dry_arms.PARENT],
        "rows_used": "train+test",
        "seed": a.seed,
        "die": dry_arms.DIE,
        "metric": dry_arms.METRIC,
        "verdict": verdict,
        "told_noise": sigmas,
        "rows": rows,
        "wall_s": round(time.perf_counter() - t0, 1),
    }
    out.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(verdict, indent=2))


if __name__ == "__main__":
    main()
