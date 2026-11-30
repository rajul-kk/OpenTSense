"""G109 integrity bars on built case sets (draft.md "Integrity bars"); exits 1 if any bar fails.

Usage: python gates/g109/check.py <v1.json> <v2 case json>...   (the .json written next to each make_cases .npz)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases as mc
from opentsense import manifest

G84_CASESET_SHA = "f5941ad74a0d62f256c052607607be24985eaaa3c43fffe3fa10514a677f6e7c"
PLUMB_K = 0.01   # every reference field is PACT's printed output, rounded to 0.01 K (dry: worst 0.0050 K on all stacks)


def check(info):
    """{bar: bool} for one v2 case set's info json."""
    stale = [p for p, h in info["inputs_sha256"].items() if manifest.file_sha256(os.path.join(ROOT, p)) != h]
    with open(mc.G84_SPLIT, encoding="utf-8") as fh:
        pin = {s: sorted(v) for s, v in json.load(fh)["programs_by_split"].items()}
    return {
        "1_inputs_unchanged": not stale and mc.G84_SPLIT_SHA == manifest.file_sha256(mc.G84_SPLIT),
        "2_split_pinned_train_norm": info["programs_by_split"] == pin and info["normalisation_programs"] == pin["train"],
        "4_plumbing": max(info["plumbing_max_dT_K"].values()) <= PLUMB_K,
    }


def main(v1_json, *v2_jsons):
    with open(v1_json, encoding="utf-8") as fh:
        ok = {"3_v1_rebuilds_g84": json.load(fh)["sha256"] == G84_CASESET_SHA}
    for path in v2_jsons:
        with open(path, encoding="utf-8") as fh:
            info = json.load(fh)
        ok |= {f"{info['spec']['stack']}:{k}": v for k, v in check(info).items()}
    print(json.dumps(ok, indent=1))
    return all(ok.values())


if __name__ == "__main__":
    sys.exit(0 if main(*sys.argv[1:]) else 1)
