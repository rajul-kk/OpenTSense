"""Capture PACT's steady conductance matrix for a G93 stack at 500 um, linearised at 358.15 K (G109 D4).

Reuses G71's capture path (`opentsense.thermal.run.run_pact(..., capture=True, return_src=True)`): writes
`gates/g109/runs/op-<stack>/{pact.A.npz, pact.b.npy, ref.npz, meta.json}`. Run inside the OpenTSense image.

Launch (Git Bash, heavy slot, Docker; S2 ~10 s / 0.5 GB, S4 ~79 s / 1.3 GB):
  C:/Users/rajul/.looptools/with_slot.sh D:/Work/FYP-search/fyp/opentsense g109-op heavy 2 15 0 \
    gates/g109/runs/capture_op.log MSYS_NO_PATHCONV=1 docker run --rm --memory 4g --cgroupns private \
    -v D:/Work/FYP-search/fyp/opentsense:/work -w /work -e PYTHONPATH=/work \
    sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
    python -B gates/g109/capture_op.py s2 s4
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g93 import stacks
from opentsense import manifest
from opentsense.thermal import run

CELL_UM = 500.0


def capture(name, out=None):
    out = out or os.path.join(HERE, "runs", f"op-{name}")
    st, P = stacks.build(name, CELL_UM)
    at = run.stack_at(st, {l.name: stacks.LEAK_T_REF_K for l in st.layers})
    os.makedirs(out, exist_ok=True)
    T, src = run.run_pact(at, P, out, capture=True, return_src=True)
    ref = os.path.join(out, "ref.npz")
    np.savez_compressed(ref, **{d: T[d] - st.ambient_K for d in T})
    meta = {
        "stack": name,
        "stack_id": st.name,
        "cell_um": CELL_UM,
        "T_ref_K": stacks.LEAK_T_REF_K,
        "grid": list(st.grid),
        "src": src,
        "pact_A_sha256": manifest.file_sha256(os.path.join(out, "pact.A.npz")),
        "ref_sha256": manifest.file_sha256(ref),
    }
    manifest.write_json(meta, os.path.join(out, "meta.json"))
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="Capture PACT operator (pact.A.npz + meta.json) for G93 S2/S4.")
    ap.add_argument("stacks", nargs="+", choices=("s2", "s4"))
    for name in ap.parse_args(argv).stacks:
        meta = capture(name)
        print(f"{name}: {meta['pact_A_sha256'][:12]} grid={meta['grid']} dies={len(meta['src'])}", flush=True)


if __name__ == "__main__":
    main()
