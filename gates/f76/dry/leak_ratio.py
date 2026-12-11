"""Leakage-to-dynamic power ratio of G92e's Ibex windows per kit and table temperature.

Usage: leak_ratio.py
"""
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from opentsense.power import maps  # noqa: E402
from opentsense.power.leaklib import TEMPS  # noqa: E402

out = {}
for kit in ("ihp", "asap7", "asap7_lvt"):
    rows = []
    for k in range(4):
        P = {T: maps.read_power(os.path.join(ROOT, "gates/g92e/runs/main", kit, "power", f"k{k}_{T}.txt"))[0] for T in TEMPS}
        dyn = sum(v[0] + v[1] for v in P[25].values())
        rows.append([sum(v[2] for v in P[T].values()) / dyn for T in TEMPS])
    out[kit] = {"temps_C": list(TEMPS), "leak_over_dyn": np.mean(rows, 0).tolist(), "window_spread": np.ptp(rows, 0).tolist()}
print(json.dumps(out, indent=1))
