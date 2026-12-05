"""G109 amendment Part E: F46's built case sets join the benchmark as tagged test sets (protocol section 3).

Rebuilds nothing. For each F46 set it re-runs F46's own pre-test checks (all test, registered counts, no group shared
with G109's train+cal, G109's sensors/R/dies/shape, sha equal to build.json's) and checks that every case carries
the expected protocol tag. It then writes one index of every benchmark test tag, with sha256, to record/amend/tags.json.
Reads structure, groups and hashes only; computes no score.
Usage (from opentsense/): python gates/g109/amend_tags.py gates/f46/cases/v1 gates/g109/record/amend/tags.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import run as f46
from opentsense.bench.cases import CaseSet

# F46 set -> (protocol tag every case must carry, benchmark role)
F46_TAGS = {
    "g71_workload": ("unseen-workload", "scored"),
    "s2_workload": ("unseen-workload", "scored"),
    "g71_ihp": ("unseen-design-ihp", "scored"),
    "g71_hotspot": ("unseen-hotspot", "scored"),
    "g71_cva6": ("unseen-design-cva6", "report only (2 groups)"),
}
# Test tags already in the benchmark: (path, tag, role, note, CaseSet sha256 from G109's README and record/amend)
EXISTING = {
    "g71_test": ("gates/g109/runs/gated/g71.npz", "unseen-workload", "scored", "G109 test split (4 programs)",
                 "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f"),
    "s2_test": ("gates/g109/runs/gated/s2.npz", "unseen-workload", "scored", "G109 test split (4 programs)",
                "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32"),
    "s4": ("gates/g109/runs/gated/s4.npz", "unseen-stack", "scored", "G109, no train/cal",
           "78c630bb897e9c31fb1ca9e402d75cfffe561b065c3a73e8ff3abd5497891b6d"),
    "cva6_k0k2": ("gates/g109/runs/amend/cva6.npz", "unseen-design", "scored", "Part A, FF corner",
                  "68fe61519c762dd94999b05df0959ef80cfea792599d9fec4a0b1e2557783e39"),
}
PROVENANCE = "built by F46 (gates/f46/build_cases.py) and scored once by F46's sealed run, 28 Nov 2026"


def check_tag(name, cs, tag):
    found = set(cs.tag[cs.split == "test"].tolist())
    if found != {tag}:
        sys.exit(f"{name}: test cases tagged {sorted(found)}, expected {tag}")


def entry(cs, mask, tag, role, note):
    return {"stack": str(cs.stack_id), "tag": tag, "role": role, "note": note, "sha256": cs.sha256(),
            "cases": int(mask.sum()), "groups": sorted(set(cs.group[mask].tolist()))}


def main(cases_dir, out):
    f46.check_pinned()
    trains = {s: CaseSet.load(str(ROOT / p)) for s, (p, _, _) in f46.STACKS.items()}
    index = {}
    for name, (path, tag, role, note, sha) in EXISTING.items():
        cs = CaseSet.load(str(ROOT / path))
        if cs.sha256() != sha:
            sys.exit(f"{name}: case set sha differs from the recorded one")
        check_tag(name, cs, tag)
        index[name] = entry(cs, cs.split == "test", tag, role, note) | {"path": path}
    for name, (tag, role) in F46_TAGS.items():
        path = Path(cases_dir) / f"{name}.npz"
        cs = CaseSet.load(str(path))
        f46.check_test_set(name, cs, trains[f46.TAGS[name][0]])
        check_tag(name, cs, tag)
        rel = path.resolve().relative_to(ROOT).as_posix()
        index[name] = entry(cs, cs.split == "test", tag, role, PROVENANCE) | {"path": rel}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print("ok", {n: (e["tag"], e["cases"]) for n, e in index.items()})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
