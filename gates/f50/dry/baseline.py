"""F50 dry, step 0: what G109's Ibex maps contain, on train/cal programs only (G84's pinned split).

- Spatial share: G109 builds the CPU die's map from G81b's per-region toggle counts (timeline.csv, sampled at the
  falling clock edge, so clock nets never count). Reports the pairwise cosine and first-axis variance share of the
  per-program mean share across train+cal programs.
- Power split: from each window's OpenSTA group totals, the share of Clock-group power and of Sequential internal
  power (mostly the flops' clock pins), i.e. what clock gating could remove.
Usage: python gates/f50/dry/baseline.py > gates/f50/dry/baseline-v1.json
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "gates/g81b/runs/g109-ibex-tt"
SPLIT = ROOT / "gates/g84/dry/cases.json"
NUM = r"([-+0-9.eE]+)"


def programs():
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    return {p: s for s in ("train", "cal") for p in by[s]}


def mean_share(prog):
    X = np.loadtxt(RUN / prog / "timeline.csv", delimiter=",")[:, 1:]
    s = X.sum(0)
    return s / s.sum() if s.sum() > 0 else None


def groups(path):
    """{group: (internal, switching, leakage, total)} from an OpenSTA report_power header."""
    out = {}
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.match(rf"^(Sequential|Combinational|Clock|Total)\s+{NUM}\s+{NUM}\s+{NUM}\s+{NUM}", line)
            if m:
                out[m.group(1)] = tuple(float(v) for v in m.groups()[1:])
                if m.group(1) == "Total":
                    return out
    return out


def cosines(M):
    U = M / np.linalg.norm(M, axis=1, keepdims=True)
    C = U @ U.T
    return C[np.triu_indices(len(M), 1)]


def first_axis(M):
    Z = M - M.mean(0)
    s = np.linalg.svd(Z, compute_uv=False) ** 2
    return float(s[0] / s.sum())


def main():
    split = programs()
    shares, rows = {}, {}
    for p in sorted(split):
        sh = mean_share(p)
        if sh is not None:
            shares[p] = sh
        g = [groups(f) for f in sorted((RUN / p / "power").glob("w*.txt"))]
        tot = np.array([x["Total"][3] for x in g])
        clk = np.array([x["Clock"][3] for x in g])
        seq_int = np.array([x["Sequential"][0] for x in g])
        rows[p] = {"split": split[p], "windows": len(g), "total_mW_mean": 1e3 * tot.mean(),
                   "clock_share": float((clk / tot).mean()), "seq_internal_share": float((seq_int / tot).mean())}
    M = np.array([shares[p] for p in sorted(shares)])
    c = cosines(M)
    busy = [r["total_mW_mean"] for p, r in rows.items() if p != "idle"]
    out = {"programs": rows, "share_programs": sorted(shares),
           "pairwise_cosine": {"median": float(np.median(c)), "min": float(c.min())},
           "first_axis_share": first_axis(M),
           "idle_over_busy_power": rows["idle"]["total_mW_mean"] / float(np.mean(busy)) if "idle" in rows else None}
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
