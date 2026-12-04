"""F50/F52 dry: does the current G84 builder (with CaseSpec.cpu_scale) rebuild est-v1's ungated case sets exactly?

The cal control (`control_cal-v1.json`) checked sets built by an earlier make_cases.py; this ties it to the file the
gated runs will use. Also checks the dry gating rows cover every kept window of each train/cal program.
Usage: python gates/f50/dry/builder_check.py <scratch dir> <out.json>
"""
import dataclasses
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
sys.path.insert(0, str(ROOT / "gates/f50"))
import make_cases
import run as f50

from opentsense import manifest
from opentsense.bench.cases import CaseSet


def main(scratch, out):
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    res = {"make_cases_sha256": manifest.file_sha256(ROOT / "gates/g84/make_cases.py")}
    split = f50.split_of()
    f50.check_complete(f50.load_rows(ROOT / "gates/f50/dry/gating-v2.jsonl"), [p for p, s in split.items() if s != "test"])
    res["dry_rows_complete"] = True
    for stack in ("g71", "s2"):
        npz = scratch / f"{stack}.npz"
        spec = dataclasses.replace(make_cases.spec_v2(str(f50.TT), stack),
                                   cpu_result_path=str(ROOT / "gates/f50/dry/est-v1/result_ungated.json"))
        make_cases.main(str(npz), spec)
        a, b = CaseSet.load(npz), CaseSet.load(ROOT / f"gates/f50/dry/est-v1/{stack}_ungated.npz")
        res[stack] = {"sha_equal": a.sha256() == b.sha256(),
                      "arrays_equal": all(np.array_equal(np.asarray(a.a[k]), np.asarray(b.a[k])) for k in b.a)}
    Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
