"""G109 integrity bars on built case sets (draft.md "Integrity bars"); exits 1 if any bar fails.

Usage: python gates/g109/check.py <v1.json> <v2 case json>...   (the .json written next to each make_cases .npz)
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases as mc
from opentsense import manifest
from opentsense.bench.cases import CaseSet

G84_CASESET_SHA = "f5941ad74a0d62f256c052607607be24985eaaa3c43fffe3fa10514a677f6e7c"
PLUMB_K = 0.01   # every reference field is PACT's printed output, rounded to 0.01 K (dry: worst 0.0050 K on all stacks)
CPU_RECORD = os.path.join(HERE, "record/ibex-tt/result.json")       # the D1 TT rerun's record
TPU = "gates/g100/record/tpu-800"


def inputs_ok(info):
    """Bar 1 (A2): every hashed input is unchanged, and the inputs are the inventory's (pin, TT activity, G100 TPU)."""
    h = info["inputs_sha256"]
    if any(manifest.file_sha256(os.path.join(ROOT, p)) != v for p, v in h.items()):
        return False
    cpu = [v for p, v in h.items() if p.endswith("result.json") and "g100" not in p]
    ok = h.get("gates/g84/dry/cases.json") == mc.G84_SPLIT_SHA and cpu == [manifest.file_sha256(CPU_RECORD)]
    if info["spec"]["stack"] != "s2":   # S2 carries no TPU
        with open(os.path.join(ROOT, TPU, "result.json"), encoding="utf-8") as fh:
            rec = json.load(fh)
        maps = np.load(os.path.join(ROOT, TPU, "maps.npz"))
        ok &= f"{TPU}/maps.npz" in h and all(abs(maps[w].sum() / rec[w]["total_W"] - 1) <= 1e-3 for w in mc.TPU_WORKLOADS)
    return ok


def check(info, cs):
    """{bar: bool} for one v2 case set: its info json and its loaded CaseSet."""
    with open(mc.G84_SPLIT, encoding="utf-8") as fh:
        pin = {s: sorted(v) for s, v in json.load(fh)["programs_by_split"].items()}
    held_out = (cs.split == "test").all() and (cs.tag == "unseen-stack").all() if info["spec"]["stack"] == "s4" \
        else not set(cs.group[cs.split != "test"]) & set(pin["test"])
    return {
        "1_inputs_are_the_inventory": inputs_ok(info),
        "2_split_pinned_train_norm": info["programs_by_split"] == pin and info["normalisation_programs"] == pin["train"]
        and held_out and cs.sha256() == info["sha256"],
        "4_plumbing": max(info["plumbing_max_dT_K"].values()) <= PLUMB_K,
    }


def main(v1_json, *v2_jsons):
    with open(v1_json, encoding="utf-8") as fh:
        ok = {"3_v1_rebuilds_g84": json.load(fh)["sha256"] == G84_CASESET_SHA}
    for path in v2_jsons:
        with open(path, encoding="utf-8") as fh:
            info = json.load(fh)
        cs = CaseSet.load(os.path.splitext(path)[0] + ".npz")
        ok |= {f"{info['spec']['stack']}:{k}": v for k, v in check(info, cs).items()}
    print(json.dumps(ok, indent=1))
    return all(ok.values())


if __name__ == "__main__":
    sys.exit(0 if main(*sys.argv[1:]) else 1)
