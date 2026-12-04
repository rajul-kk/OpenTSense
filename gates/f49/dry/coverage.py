"""F49 dry, step 0 (train/cal programs only, G84's pinned split): does G81f's DRAM traffic line up with G109's Ibex
windows, and how much of the DRAM power moves with the workload?

Per program: G81f window count vs G109's TT timeline rows (both 1,000 CPU cycles); H1 transactions; the dynamic
share of DRAM energy; and the window-to-window coefficient of variation of total and dynamic DRAM power (seed 0).
Usage: python gates/f49/dry/coverage.py > gates/f49/dry/coverage-v1.json
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
F = ROOT / "gates/g81f/runs/main"
TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
SPLIT = ROOT / "gates/g84/dry/cases.json"


def main():
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    out = {}
    for split in ("train", "cal"):
        for p in sorted(by[split]):
            z = np.load(F / f"{p}_H1.npz")
            tot, dyn = z["s0_total_J"], z["s0_dyn_J"]
            rows = len(np.loadtxt(TT / p / "timeline.csv", delimiter=","))
            h1 = json.loads((F / f"{p}.json").read_text(encoding="utf-8"))["H1"]
            full = tot[:-1]                                         # the last window is partial
            out[p] = {"split": split, "f_windows": len(tot), "tt_rows": rows, "aligned": len(tot) == rows,
                      "txn": h1["txn"], "dyn_share": float(dyn.sum() / tot.sum()),
                      "cv_total": float(full.std() / full.mean()),
                      "cv_dyn": float(dyn[:-1].std() / dyn[:-1].mean()) if dyn[:-1].mean() > 0 else None,
                      "mean_J_per_window": float(full.mean())}
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
