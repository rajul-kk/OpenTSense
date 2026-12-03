"""F44 (G85) dry: capture PACT's steady operator for the G71 3D stack at each bond area resistance R''.

Only the bond layer changes: k = t / R'' (t = 20 um, the G71 bond), plus one thin-bond control (t = 2 um at the
hybrid R'') that separates the lateral-spreading side effect of a high-k thick layer from R'' itself.
Each tier writes `runs/op-<tier>/{pact.A.npz, ref.npz, meta.json}`; meta.json carries PACT's own steady maps vs
the captured operator's solve at the same power (parity, max |dT| K). Run inside the OpenTSense image:

  C:/Users/rajul/.looptools/with_slot.sh D:/Work/FYP-search/fyp/opentsense f44-op heavy 2 20 0 \
    gates/f44/runs/capture.log MSYS_NO_PATHCONV=1 docker run --rm --memory 3g --cgroupns private \
    -v D:/Work/FYP-search/fyp/opentsense:/work -w /work -e PYTHONPATH=/work \
    sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
    python -B gates/f44/capture_bond.py
"""
import argparse
import dataclasses
import os
import sys
import time

import numpy as np
import scipy.sparse as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g84.make_cases import _make_solver
from opentsense import manifest
from opentsense.stack import model
from opentsense.thermal import run

BOND_UM = 20.0
# tier -> (R'' in mm^2 K/W, bond thickness um). r13 is G71 as built (20 um at k 1.5). r0p3_thin added 24 Nov
# (owner decision 2: thin twin at the steepest tier).
TIERS = {"r13": (BOND_UM / 1.5, BOND_UM), "r10": (10.0, BOND_UM), "r5": (5.0, BOND_UM), "r2p5": (2.5, BOND_UM),
         "r1p2": (1.2, BOND_UM), "r0p3": (0.3, BOND_UM), "r1p2_thin": (1.2, 2.0), "r0p3_thin": (0.3, 2.0)}
STACK_YAML = os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml")
MAPS = os.path.join(ROOT, "gates", "g71", "inputs", "maps.npz")


def tier_stack(r_mm2, t_um):
    """G71 3D stack with the bond layer at area resistance r_mm2 (mm^2 K/W) and thickness t_um."""
    st = model.load(STACK_YAML)
    k = st.materials["bond"].k if (r_mm2, t_um) == TIERS["r13"] else t_um / r_mm2   # r13: G71's k bit for bit
    mats = dict(st.materials)
    mats["bond"] = dataclasses.replace(mats["bond"], k=k)
    layers = [dataclasses.replace(lay, thickness_um=t_um) if lay.name == "bond" else lay for lay in st.layers]
    return dataclasses.replace(st, materials=mats, layers=layers), k


def capture(tier):
    r_mm2, t_um = TIERS[tier]
    out = os.path.join(HERE, "runs", f"op-{tier}")
    done = os.path.join(out, "meta.json")
    if os.path.exists(done):
        print(f"{tier}: exists, skipped", flush=True)
        return None
    st, k = tier_stack(r_mm2, t_um)
    Z = np.load(MAPS)
    P0 = {"top": Z["tpu_s0"], "bot": Z["cpu_s0"]}
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    T, src = run.run_pact(st, P0, out, capture=True, return_src=True)
    wall = time.time() - t0
    _, dies, solve = _make_solver(st, sp.load_npz(os.path.join(out, "pact.A.npz")), src)
    Ts = solve([P0])[0]
    parity = {d: float(np.abs(Ts[i] - (T[d] - st.ambient_K)).max()) for i, d in enumerate(dies)}
    np.savez_compressed(os.path.join(out, "ref.npz"), **{d: T[d] - st.ambient_K for d in T})
    meta = {"tier": tier, "r_mm2K_per_W": r_mm2, "bond_um": t_um, "bond_k": k, "src": src,
            "parity_max_dT_K": parity, "capture_wall_s": round(wall, 1),
            "peak_rise_s0_K": {d: float((T[d] - st.ambient_K).max()) for d in T},
            "pact_A_sha256": manifest.file_sha256(os.path.join(out, "pact.A.npz")),
            "inputs_sha256": {os.path.relpath(p, ROOT).replace(os.sep, "/"): manifest.file_sha256(p)
                              for p in (STACK_YAML, MAPS, __file__)}}
    manifest.write_json(meta, done)
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="Capture PACT operators for the F44 bond-resistance tiers.")
    ap.add_argument("tiers", nargs="*", default=list(TIERS), choices=list(TIERS))
    for tier in ap.parse_args(argv).tiers:
        m = capture(tier)
        if m:
            print(f"{tier}: R''={m['r_mm2K_per_W']:.3g} k={m['bond_k']:.3g} wall={m['capture_wall_s']} s "
                  f"parity={m['parity_max_dT_K']} peak={m['peak_rise_s0_K']}", flush=True)


if __name__ == "__main__":
    main()
