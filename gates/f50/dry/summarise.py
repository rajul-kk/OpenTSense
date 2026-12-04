"""F50 dry, step 2: summarise gating-v1.jsonl (train/cal programs only).

Per arm (ungated, flop, tree):
- per-program mean power; spread across busy programs (max/min, G109's 1.25x is the ungated value); idle/busy;
- within-program variation across windows (CV);
- shape: cosine of each arm's per-program mean 4 x 4 OpenSTA map with G109's toggle share for that program, and the
  pairwise cosine / first-axis share of the arm's maps across programs;
- noise floor: every statistic again on the first and the second half of each program's windows (contiguous, since
  neighbouring windows are correlated); the half-to-half gap is the dry floor.
Usage: python gates/f50/dry/summarise.py gates/f50/dry/gating-v1.jsonl > gates/f50/dry/summary-v1.json
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
ARMS = ("ungated", "flop", "tree")


def share(prog, windows):
    """G109's toggle share over the same intervals as the VCD windows (window at s = timeline row at s + 1,000)."""
    T = np.loadtxt(TT / prog / "timeline.csv", delimiter=",")
    starts = np.loadtxt(TT / "windows" / f"{prog}.txt", dtype=np.int64).ravel()
    want = {int(starts[int(w[1:])]) + 1000 for w in windows}
    X = T[np.isin(T[:, 0].astype(np.int64), list(want)), 1:]
    if len(X) != len(want):
        raise ValueError(f"{prog}: {len(X)} timeline rows for {len(want)} windows")
    s = X.sum(0)
    return s / s.sum() if s.sum() > 0 else None


def cos(a, b):
    return float(a @ b / np.linalg.norm(a) / np.linalg.norm(b))


def pairwise(M):
    U = M / np.linalg.norm(M, axis=1, keepdims=True)
    C = U @ U.T
    return C[np.triu_indices(len(M), 1)]


def first_axis(M):
    s = np.linalg.svd(M - M.mean(0), compute_uv=False) ** 2
    return float(s[0] / s.sum())


def stats(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["program"]].append(r)
    out = {}
    for arm in ARMS:
        P = {p: np.array([r[f"{arm}_W"] for r in rs]) for p, rs in by.items()}
        M = {p: np.mean([r[f"{arm}_map"] for r in rs], axis=0) for p, rs in by.items()}
        busy = {p: v.mean() for p, v in P.items() if p != "idle"}
        progs = sorted(M)
        maps = np.array([M[p] / M[p].sum() for p in progs])
        sh = {p: share(p, [r["window"] for r in by[p]]) for p in progs}
        pc = pairwise(maps)
        out[arm] = {
            "mean_mW": {p: 1e3 * float(v.mean()) for p, v in P.items()},
            "busy_spread": float(max(busy.values()) / min(busy.values())),
            "idle_over_busy": float(P["idle"].mean() / np.mean(list(busy.values()))) if "idle" in P else None,
            "within_cv_median": float(np.median([v.std() / v.mean() for v in P.values() if v.mean() > 0])),
            "cos_to_g109_share": {p: cos(M[p], sh[p]) for p in progs if sh[p] is not None},
            "pairwise_cos_median": float(np.median(pc)), "pairwise_cos_min": float(pc.min()),
            "first_axis": first_axis(maps)}
    return out


def main():
    rows = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
    n = defaultdict(int)
    for r in rows:
        n[r["program"]] += 1
    first = [r for r in rows if int(r["window"][1:]) < n[r["program"]] // 2]
    second = [r for r in rows if int(r["window"][1:]) >= n[r["program"]] // 2]
    out = {"windows": len(rows), "programs": sorted(n), "all": stats(rows),
           "first_half": stats(first), "second_half": stats(second)}
    flo = {}
    for arm in ARMS:
        o, e = out["first_half"][arm], out["second_half"][arm]
        flo[arm] = {k: abs(o[k] - e[k]) for k in ("busy_spread", "idle_over_busy", "within_cv_median",
                                                  "pairwise_cos_median", "first_axis") if o[k] is not None}
    out["noise_floor_half_gap"] = flo
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
