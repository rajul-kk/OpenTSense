"""F44 (G85) dry: build one G109-v2 g71 case set per bond tier, identical except for the thermal operator.

Same programs, TPU draws, split, sensors and noise draws as `gates/g109/runs/gated/g71.npz`: G84's builder runs
unchanged with `factor()` swapped for the tier's captured operator (`capture_bond.py`). The swap is done here, not
by editing `gates/g84/make_cases.py`, because G109's records pin that file's sha256 (L91).
Control: tier r13 (G71 as built) must reproduce G109's gated g71 CaseSet sha256 exactly.

    python gates/f44/build.py [tier ...]      ->  gates/f44/runs/cases/<tier>.npz + .json
"""
import argparse
import json
import os
import sys

import scipy.sparse as sp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f44.capture_bond import TIERS, tier_stack
from gates.g84 import make_cases
from opentsense import manifest

G109_G71_SHA = "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f"
CPU_RUN = os.path.join(ROOT, "gates", "g81b", "runs", "g109-ibex-tt")


def record_tier_inputs(case_npz, op, meta):
    """Make the case json name the tier's operator, not G71's (make_cases hashes G71's paths unconditionally)."""
    path = os.path.splitext(case_npz)[0] + ".json"
    with open(path, encoding="utf-8") as fh:
        info = json.load(fh)
    rel = lambda p: os.path.relpath(p, ROOT).replace(os.sep, "/")
    ins = info["inputs_sha256"]
    for p in ("configs/stacks/g71_3d.yaml", "gates/g71/runs/main/3d/operator/pact.A.npz", "gates/g71/runs/main/3d_fields.npz"):
        ins.pop(p, None)
    for p in (os.path.join(op, "pact.A.npz"), os.path.join(op, "meta.json"), os.path.join(HERE, "capture_bond.py"), __file__):
        ins[rel(p)] = manifest.file_sha256(p)
    info["inputs_sha256"] = dict(sorted(ins.items()))
    info["plumbing_max_dT_K"] = meta["parity_max_dT_K"]
    info["plumbing_note"] = "tier operator vs PACT's own steady maps at G71's s0 power (capture_bond.py)"
    info["spec"]["op_dir"] = rel(op)
    manifest.write_json(info, path)


def build(tier):
    op = os.path.join(HERE, "runs", f"op-{tier}")
    with open(os.path.join(op, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    if (meta["r_mm2K_per_W"], meta["bond_um"]) != TIERS[tier]:
        raise ValueError(f"{tier}: operator was captured for {meta['r_mm2K_per_W']}, {meta['bond_um']} um")
    st, _ = tier_stack(*TIERS[tier])
    A = sp.load_npz(os.path.join(op, "pact.A.npz"))
    if manifest.file_sha256(os.path.join(op, "pact.A.npz")) != meta["pact_A_sha256"]:
        raise ValueError(f"{tier}: pact.A.npz does not match its meta.json")
    out = os.path.join(HERE, "runs", "cases", f"{tier}.npz")
    orig = make_cases.factor
    make_cases.factor = lambda: make_cases._make_solver(st, A, meta["src"])
    try:
        info = make_cases.main(out, make_cases.spec_v2(cpu_run_dir=CPU_RUN, stack="g71"))
    finally:
        make_cases.factor = orig
    if tier != "r13":
        record_tier_inputs(out, op, meta)
    tier_info = {"tier": tier, "case_sha256": info["sha256"], "operator": meta}
    if tier == "r13":
        tier_info["reproduces_g109_g71"] = info["sha256"] == G109_G71_SHA
    manifest.write_json(tier_info, os.path.join(HERE, "runs", "cases", f"{tier}.tier.json"))
    return tier_info


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build F44 per-tier g71 case sets.")
    ap.add_argument("tiers", nargs="*", default=list(TIERS), choices=list(TIERS))
    for tier in ap.parse_args(argv).tiers:
        t = build(tier)
        print(tier, t["case_sha256"][:12], t.get("reproduces_g109_g71", ""), flush=True)


if __name__ == "__main__":
    main()
