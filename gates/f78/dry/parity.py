"""F78 dry: the own sparse network (opentsense.thermal.network) against PACT's captured operator at fixed k, as the
response of each die to 1 W spread over each of G109's 10 x 10 bins, on OpenTSense stacks.
Usage (from opentsense/): python gates/f78/dry/parity.py <out.json> [--htc-scale X] [stack ...]   (stacks: g71_3d f74_fresh)
--htc-scale gives the network a wrong sink film (control: the statistic must move past the bar).
"""
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.g84.make_cases import bin_slices
from opentsense import manifest
from opentsense.stack import model
from opentsense.thermal import native
from opentsense.thermal import network as nw

STACKS = {"g71_3d": "gates/g71/runs/main/3d/operator/pact.A.npz",
          "f74_fresh": "gates/f74/runs/op-f74_fresh/pact.A.npz"}


def basis(stack):
    """G109's bin basis: one unit-sum bin per die, die-major then row-major (our rows)."""
    nx, ny = stack.grid
    dies = [d.name for d in stack.dies]
    out = []
    for d in dies:
        for r, c in bin_slices(0, ny, 0, nx):
            M = np.zeros((ny, nx))
            M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            out.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    return out


def network_response(stack, pats):
    """(n, D, ny, nx) rise from the network, in our row order like native.solver's output."""
    net = nw.Network(stack)
    nx, ny = stack.grid
    dies = [d.name for d in stack.dies]
    B = np.zeros((net.n, len(pats)))
    for k, pat in enumerate(pats):
        for d in dies:
            p = net.src[d]
            B[p * nx * ny:(p + 1) * nx * ny, k] = pat[d].ravel()
    X = nw.factor(net.matrix()).solve(B)
    out = np.stack([X[net.src[d] * nx * ny:(net.src[d] + 1) * nx * ny].T.reshape(-1, ny, nx) for d in dies], axis=1)
    return out, net


def main(out, names, htc_scale=1.0):
    res = {}
    for s in names:
        path = ROOT / f"configs/stacks/{s}.yaml"
        st = model.load(path)
        pats = basis(st)
        pact_solve = native.solver(st, sp.load_npz(ROOT / STACKS[s]))
        st.htc *= htc_scale
        t0 = time.perf_counter()
        R_net, net = network_response(st, pats)
        t_net = time.perf_counter() - t0
        R_pact = np.concatenate([pact_solve(pats[k:k + 100]) for k in range(0, len(pats), 100)])
        diff = np.abs(R_net - R_pact)
        res[s] = {"stack_sha256": manifest.file_sha256(str(path)), "pact_A_sha256": manifest.file_sha256(str(ROOT / STACKS[s])),
                  "htc_scale": htc_scale, "nodes": int(net.n), "edges": len(net.g), "network_wall_s": round(t_net, 1),
                  "max_abs_diff_K_per_W": float(diff.max()), "max_rel_diff": float((diff / np.abs(R_pact)).max()),
                  "pact_R_max_K_per_W": float(R_pact.max()), "pact_R_min_K_per_W": float(R_pact.min())}
        print(s, res[s], flush=True)
        manifest.write_json(res, out)


if __name__ == "__main__":
    args = sys.argv[2:]
    scale = float(args.pop(args.index("--htc-scale") + 1)) if "--htc-scale" in args else 1.0
    args = [a for a in args if a != "--htc-scale"]
    main(sys.argv[1], args or list(STACKS), scale)
