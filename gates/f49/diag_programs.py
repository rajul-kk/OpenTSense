"""F49 post-hoc diagnostic (after the sealed verdict; changes nothing in it): ridge_map's per-test-program median
errors on the DRAM dies of the gated `real` set, to see which programs drive the result.
Usage: python gates/f49/diag_programs.py [gated dir]  -> <gated dir>/diag_programs.json
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f49 import run as f49
from gates.g110 import run as g110
from opentsense.bench.cases import CaseSet


def main(gated=None):
    gated = Path(gated or ROOT / "gates/f49/runs/gated")
    res = json.loads((gated / "result.json").read_text(encoding="utf-8"))
    real = CaseSet.load(gated / "s2_real.npz")
    if real.sha256() != res["case_sets"]["real"]:
        sys.exit("s2_real.npz is not the gated case set")
    _, per, groups, dies = g110._score_seen(real, (f49.GATE_EST,), "test")
    out = {}
    for k in f49.BARS:
        out[k] = {d: {str(g): float(v) for g, v in g110.group_medians(per[f49.GATE_EST][k][:, dies.index(d)], groups).items()}
                  for d in f49.DRAM_DIES}
    # the diagnostic must reproduce the gated per-die score
    for k in f49.BARS:
        for d in f49.DRAM_DIES:
            if not np.isclose(np.mean(list(out[k][d].values())), res["gate"]["per_die"][d][k], rtol=1e-9):
                sys.exit(f"diagnostic does not reproduce the gated {k} on {d}")
    (gated / "diag_programs.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for k in f49.BARS:
        print(k)
        for d in f49.DRAM_DIES:
            print(" ", d, {g: round(v, 3) for g, v in out[k][d].items()})


if __name__ == "__main__":
    main(*sys.argv[1:])
