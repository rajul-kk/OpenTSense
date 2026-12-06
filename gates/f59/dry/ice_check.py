"""F59 dry: 3D-ICE on the g71 BSPDN variant at G71's seed-0 power against the variant's PACT capture (ref.npz), and
the same pair for G71's frontside stack (G71's stored 3d_fields), so the BSPDN gap is read against the solvers' own.

Usage (OpenTSense image, repo root): python gates/f59/dry/ice_check.py <dry dir>
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.f59 import variant  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.thermal.run import run_3dice  # noqa: E402


def main(d):
    op = variant.op_dir(d, "g71")
    meta = json.load(open(os.path.join(op, "meta.json")))
    if (meta["stack"], meta["variant"], meta["params"]) != ("g71", "bspdn", variant.DEFAULTS) or             manifest.file_sha256(os.path.join(op, "ref.npz")) != meta["ref_sha256"]:
        raise SystemExit(f"{op} is not the gated g71 BSPDN capture it records")
    st, P = variant.build("g71")
    T = run_3dice(st, P, os.path.join(d, "ice-g71_bs"))
    ref = np.load(os.path.join(op, "ref.npz"))
    F = np.load(os.path.join(ROOT, "gates/g71/runs/main/3d_fields.npz"))
    out = {}
    for die in ("top", "bot"):
        ice = T[die] - st.ambient_K
        out[die] = {"bspdn_max_abs_K": float(np.abs(ice - ref[die]).max()), "bspdn_peak_ice": float(ice.max()),
                    "bspdn_peak_pact": float(ref[die].max()),
                    "frontside_max_abs_K": float(np.abs(F[f"s0_{die}_ice"] - F[f"s0_{die}_pact"]).max())
                    if f"s0_{die}_ice" in F else None}
    out["ref_sha256"] = meta["ref_sha256"]
    manifest.write_json(out, os.path.join(d, "ice_check.json"))
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])
