"""F45 worlds: G71 3D stack at a bond R'' and a sink-HTC scale; PACT operator capture and G109-v2 case build."""
import argparse
import dataclasses
import json
import os
import sys
import time

import numpy as np
import scipy.sparse as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f44.build import CPU_RUN, record_tier_inputs
from gates.f44.capture_bond import BOND_UM, MAPS, STACK_YAML, TIERS, tier_stack
from gates.g84 import make_cases
from gates.g84.make_cases import _make_solver
from opentsense import manifest
from opentsense.thermal import run

HTC_GRID = (0.7, 1.0, 1.4)
BONDS = ("r13", "r10", "r5", "r2p5", "r1p2", "r0p3")          # F44's 20 um tiers
# grid: every bond tier x HTC scale (HTC 1.0 = F44's own operators, not recaptured); held-out worlds are off-grid
GRID = {f"{b}_h{h:g}": (TIERS[b][0], h) for b in BONDS for h in HTC_GRID}
HELD_OUT = {"x7_h0.85": (7.0, 0.85), "x3.5_h1.2": (3.5, 1.2), "x0.6_h0.8": (0.6, 0.8)}
WORLDS = GRID | HELD_OUT


def world_stack(r_mm2, htc_scale):
    st, k = tier_stack(r_mm2, BOND_UM)
    return (st if htc_scale == 1.0 else dataclasses.replace(st, htc=st.htc * htc_scale)), k


def f44_dir(name):
    """F44's operator/case for an HTC-1 grid world, else None."""
    bond, h = name.rsplit("_h", 1)
    return bond if float(h) == 1.0 and bond in BONDS else None


def op_dir(name):
    return os.path.join(ROOT, "gates/f44/runs", f"op-{f44_dir(name)}") if f44_dir(name) else os.path.join(HERE, "runs", f"op-{name}")


def capture(name):
    out = op_dir(name)
    if os.path.exists(os.path.join(out, "meta.json")):
        return None
    r_mm2, h = WORLDS[name]
    st, k = world_stack(r_mm2, h)
    Z = np.load(MAPS)
    P0 = {"top": Z["tpu_s0"], "bot": Z["cpu_s0"]}
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    T, src = run.run_pact(st, P0, out, capture=True, return_src=True)
    _, dies, solve = _make_solver(st, sp.load_npz(os.path.join(out, "pact.A.npz")), src)
    Ts = solve([P0])[0]
    np.savez_compressed(os.path.join(out, "ref.npz"), **{d: T[d] - st.ambient_K for d in T})
    meta = {"world": name, "r_mm2K_per_W": r_mm2, "bond_um": BOND_UM, "bond_k": k, "htc_scale": h, "htc": st.htc,
            "src": src, "capture_wall_s": round(time.time() - t0, 1),
            "parity_max_dT_K": {d: float(np.abs(Ts[i] - (T[d] - st.ambient_K)).max()) for i, d in enumerate(dies)},
            "pact_A_sha256": manifest.file_sha256(os.path.join(out, "pact.A.npz")),
            "inputs_sha256": {os.path.relpath(p, ROOT).replace(os.sep, "/"): manifest.file_sha256(p)
                              for p in (STACK_YAML, MAPS, __file__)}}
    manifest.write_json(meta, os.path.join(out, "meta.json"))
    return meta


def case_path(name):
    if f44_dir(name):
        return os.path.join(ROOT, "gates/f44/runs/cases", f"{f44_dir(name)}.npz")
    return os.path.join(HERE, "runs", "cases", f"{name}.npz")


def build(name):
    out = case_path(name)
    if os.path.exists(out):
        return None
    op = op_dir(name)
    with open(os.path.join(op, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    if (meta["r_mm2K_per_W"], meta["htc_scale"]) != WORLDS[name]:
        raise ValueError(f"{name}: operator was captured for {meta['r_mm2K_per_W']}, htc x{meta['htc_scale']}")
    A = sp.load_npz(os.path.join(op, "pact.A.npz"))
    if manifest.file_sha256(os.path.join(op, "pact.A.npz")) != meta["pact_A_sha256"]:
        raise ValueError(f"{name}: pact.A.npz does not match its meta.json")
    st, _ = world_stack(*WORLDS[name])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    orig = make_cases.factor
    make_cases.factor = lambda: make_cases._make_solver(st, A, meta["src"])
    try:
        info = make_cases.main(out, make_cases.spec_v2(cpu_run_dir=CPU_RUN, stack="g71"))
    finally:
        make_cases.factor = orig
    record_tier_inputs(out, op, meta)
    js = os.path.splitext(out)[0] + ".json"
    with open(js, encoding="utf-8") as fh:
        rec = json.load(fh)
    rec["inputs_sha256"]["gates/f45/worlds.py"] = manifest.file_sha256(__file__)
    rec["world"] = {"name": name, "r_mm2K_per_W": WORLDS[name][0], "htc_scale": WORLDS[name][1]}
    manifest.write_json(rec, js)
    return info["sha256"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", choices=("capture", "build"))
    ap.add_argument("worlds", nargs="*")
    a = ap.parse_args(argv)
    names = a.worlds or [w for w in WORLDS if not f44_dir(w)]
    for name in names:
        r = capture(name) if a.step == "capture" else build(name)
        print(name, "exists, skipped" if r is None else (r if isinstance(r, str) else
              f"wall {r['capture_wall_s']} s parity {r['parity_max_dT_K']}"), flush=True)


if __name__ == "__main__":
    main()
