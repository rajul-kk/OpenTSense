"""F49 dry, step 2 (train/cal programs only; option B, owner 27 Nov): S2 case sets with real DRAM maps at S2's budget.

Arms (all `g84/make_cases.py` v2 on S2, G109's TT CPU activity, the same seed and sensor noise stream):
- `seeded`: G109's seeded DRAM maps (control: T and P must equal G109's S2 set);
- `real`: per-segment DRAM maps from `banks.py` (8 banks + IO per die, each die its own controller schedule), one
  factor putting the train-median program's mean die power at 1.5 W (stacks.S2_DRAM_W);
- `shuffled`: `real` with each train/cal program's DRAM energies moved to another train/cal program (a seeded
  derangement): the can-fail control; if the estimators score the same as on `real`, workload pairing does not matter.
Test programs have no DRAM energies in the dry, so they keep the seeded maps; they are never scored here.

Scored: G110's within-train grouped 5-fold CV (`g110/dry/floor.py`), seeds 0-2, mean over train programs, on every
DRAM die and on the base die. Also per arm: DRAM-die watts (train-median), and (a)'s moving component on the DRAM
dies: within each program, the distance between consecutive segments' peak cells, counted only where the old peak
cell cools by more than the sensor noise (0.1 K).
Usage: python gates/f49/dry/estimators.py <banks dir> <out dir>
"""
import dataclasses
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
sys.path.insert(0, str(ROOT / "gates/g110/dry"))
import floor  # G110's dry CV, unchanged
import make_cases  # G84/G109's builder

from opentsense import manifest
from opentsense.bench.cases import CaseSet

TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
G109_S2 = ROOT / "gates/g109/runs/gated/s2.npz"
SPLIT = ROOT / "gates/g84/dry/cases.json"
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
SEEDS = (0, 1, 2)
NOISE_K = 0.1


def derangement(progs, seed=49):
    """{program: source program}, no program mapped to itself."""
    rng = np.random.default_rng(seed)
    while True:
        perm = list(rng.permutation(progs))
        if all(a != b for a, b in zip(progs, perm, strict=True)):
            return dict(zip(progs, perm, strict=True))


def shuffled_dir(banks, out, progs):
    """Copy banks/<src>.{npz,json} to out/<prog>.{npz,json}; window counts follow the target program's timeline."""
    out.mkdir(parents=True, exist_ok=True)
    src = derangement(progs)
    rows = {p: len(np.loadtxt(TT / p / "timeline.csv", delimiter=",")) for p in progs}
    for p, s in src.items():
        z = np.load(banks / f"{s}.npz")
        info = json.loads((banks / f"{s}.json").read_text(encoding="utf-8"))
        n, m = rows[p], info["windows"]
        idx = np.arange(n) * m // n                          # stretch or squeeze the source's windows onto p's
        np.savez_compressed(out / f"{p}.npz", **{k: z[k][idx] for k in z.files})
        (out / f"{p}.json").write_text(json.dumps({**info, "windows": n, "source": s}), encoding="utf-8")
    return src


def errors(cs, dies):
    """{die: {estimator: {metric: [mean over train programs, per seed]}}} from out-of-fold predictions."""
    tr = cs.idx("train")
    out = {d: {n: {k: [] for k in floor.KEYS} for n in NAMES} for d in dies}
    for seed in SEEDS:
        per, _ = floor.oof(cs, NAMES, seed)
        for d in dies:
            di = list(cs.dies).index(d)
            for n in NAMES:
                for k in floor.KEYS:
                    g = floor.group_means(per[n][k][:, di], cs.group[tr])
                    out[d][n][k].append(float(np.mean(list(g.values()))))
    return out


def moving(cs, dies, progs):
    """Per DRAM die: median over programs of the summed peak displacement (cells) where the old peak cools > noise."""
    res = {}
    for d in dies:
        di = list(cs.dies).index(d)
        per = []
        for p in progs:
            T = cs.T[cs.group == p][:, di].astype(float)
            flat = T.reshape(len(T), -1)
            pk = flat.argmax(1)
            tot = 0.0
            for a, b in zip(range(len(T) - 1), range(1, len(T)), strict=True):
                if pk[a] != pk[b] and flat[a, pk[a]] - flat[b, pk[a]] > NOISE_K:
                    ya, xa = divmod(int(pk[a]), T.shape[2]); yb, xb = divmod(int(pk[b]), T.shape[2])
                    tot += float(np.hypot(ya - yb, xa - xb))
            per.append(tot)
        res[d] = {"median_cells": float(np.median(per)), "max_cells": float(np.max(per))}
    return res


def main(banks, out_dir):
    banks, out_dir = Path(banks), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    trcal = sorted(set(by["train"]) | set(by["cal"]))
    src = shuffled_dir(banks, out_dir / "banks_shuffled", trcal) if not (out_dir / "banks_shuffled").exists() else None
    dirs = {"seeded": None, "real": banks, "shuffled": out_dir / "banks_shuffled"}
    summary = {"shuffle_source": src, "arms": {}}
    for arm, ddir in dirs.items():
        npz = out_dir / f"s2_{arm}.npz"
        if not npz.exists():
            t0 = time.time()
            spec = dataclasses.replace(make_cases.spec_v2(str(TT), "s2"), dram_dir=str(ddir) if ddir else None)
            make_cases.main(str(npz), spec)
            print(arm, "built", round(time.time() - t0), "s", flush=True)
        cs = CaseSet.load(npz)
        core = [d for d in cs.dies if d != "base"]
        P = cs.P.astype(float)                                   # (cases, dies, bins) W
        tr = cs.idx("train")
        prog_w = {g: P[tr][cs.group[tr] == g][:, :len(core)].sum(2).mean() for g in sorted(set(cs.group[tr]))}
        row = {"case_set_sha256": cs.sha256(), "train_median_dram_die_W": float(np.median(list(prog_w.values()))),
               "moving": moving(cs, core, trcal)}
        if abs(row["train_median_dram_die_W"] - 1.5) > 0.05:      # every arm is at S2's budget (option B)
            raise SystemExit(f"{arm}: train-median DRAM die {row['train_median_dram_die_W']:.3f} W, not 1.5 W")
        if arm == "seeded":
            g = CaseSet.load(G109_S2)
            row["control_T_P_equal_g109"] = bool(np.array_equal(cs.T, g.T) and np.array_equal(cs.P, g.P))
            row["control_readings_max_diff"] = float(np.abs(cs.readings - g.readings).max())
        t0 = time.time()
        row["errors"] = errors(cs, core + ["base"])
        row["cv_s"] = round(time.time() - t0)
        summary["arms"][arm] = row
        print(arm, "cv", row["cv_s"], "s", flush=True)
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    manifest.write(str(out_dir / "manifest.json"), {"script": "gates/f49/dry/estimators.py", "banks": str(banks),
                                                   "seeds": list(SEEDS), "estimators": list(NAMES)})
    print("wrote", out_dir / "summary.json")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
