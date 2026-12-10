"""F69b/F70 check: 3D-ICE fixed-k baseline against G109's PACT rows, per cached cal case (max and mean |dT|, K).
Usage (opentsense/): python gates/f69/dry/gap.py [arm, default fixed]
"""
import glob
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from gates.g93 import stacks  # noqa: E402

z = np.load(os.path.join(ROOT, "gates/g109/runs/gated/s2.npz"))
arm = sys.argv[1] if len(sys.argv) > 1 else "fixed"
st, P_nom = stacks.build("s2", 500.0)
j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])   # as make_cases.factor_s
gaps = []
for f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "ice", "cache", arm, "*.npz")):
    i = int(os.path.basename(f)[:-4])
    if z["split"][i] != "cal":
        continue
    T = np.load(f)["T"]
    d = T[:, i0:i1, j0:j1] - z["T"][i]
    flip = T[:, ::-1][:, i0:i1, j0:j1] - z["T"][i]
    gaps.append((np.abs(d).max(), np.abs(d).mean(), np.abs(flip).max(), float(z["T"][i].max())))
g = np.array(gaps)
print(f"{len(g)} cases; max|dT| median {np.median(g[:, 0]):.3f} K, mean|dT| median {np.median(g[:, 1]):.3f} K; "
      f"row-flipped max|dT| median {np.median(g[:, 2]):.3f} K; G109 peak rise median {np.median(g[:, 3]):.1f} K")
