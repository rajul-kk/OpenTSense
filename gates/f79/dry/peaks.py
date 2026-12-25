"""F79 dry probe: the worst corner's peak per window with dynamic power only and at the real leakage.

Usage (repo root): python -B gates/f79/dry/peaks.py <out.json>
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import range_proof as rp  # noqa: E402

from opentsense.power.leaklib import TEMPS  # noqa: E402
from opentsense.thermal import electrothermal as et, runaway  # noqa: E402


def main(out):
    """Peaks at the nominal chip (358.15 K) and the worst range corner (all k and htc low, dyn high, +10 K)."""
    net, cases = rp.load()
    Ls, film, S, M = rp.parts(net)
    chips = {"nominal": (1.0, 1.0, 1.0, rp.T_HOT), "worst": (1 - rp.K_REL, 1 - rp.HTC_REL, 1 + rp.DYN_REL, rp.T_HOT + rp.AMB_K)}
    doc = {}
    for name, (k, cool, dy, amb) in chips.items():
        R = rp.reduce(film + cool * S + k * sum(Ls.values()), M)[0]
        for w, (L, dyn, tl) in cases.items():
            o = runaway.classify(R, dyn * dy, et.LeakModel(TEMPS, L, tl, len(dyn), 1.0), amb, **rp.NEWTON)
            doc[f"{name}_{w}"] = {"dyn_only_peak_K": float((amb + R @ (dyn * dy)).max()), "status_at_1": o.status,
                                  "peak_at_1_K": float(o.T.max())}
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1, allow_nan=False)


if __name__ == "__main__":
    main(sys.argv[1])
