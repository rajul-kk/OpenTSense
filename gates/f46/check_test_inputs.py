"""F46 pre-registration input check (A26): every pre-test control `run.py` applies, on every built tag, before the
registration is queued. Reads structure, group names and hashes only; computes and prints no temperature or score.
Usage (from opentsense/): python gates/f46/check_test_inputs.py <cases dir> <out json>
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import run as f46
from opentsense.bench.cases import CaseSet


def main(cases_dir, out):
    f46.check_pinned()
    trains = {s: CaseSet.load(str(ROOT / p)) for s, (p, _, _) in f46.STACKS.items()}
    res = {"pinned": True, "tags": {}}
    for t, (stack, k, n) in f46.TAGS.items():
        cs = CaseSet.load(str(Path(cases_dir) / f"{t}.npz"))
        f46.check_test_set(t, cs, trains[stack])
        res["tags"][t] = {"ok": True, "groups": sorted(set(cs.group.tolist())), "cases": cs.N, "sha256": cs.sha256()}
    f46._write_json_atomic(res, Path(out))
    print("ok", {t: (len(v["groups"]), v["cases"]) for t, v in res["tags"].items()})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
