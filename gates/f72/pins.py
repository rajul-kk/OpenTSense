"""Write gates/f72/pins.json: sha256 of every file the gated run reads (the dry rehearsal's reads with F68's capture
swapped for f72-v1's, plus F68's code closure, F68's runner and F71's depth.py; run.py itself is pinned in the
registration, since it holds PINS_SHA).
Usage (opentsense/): python gates/f72/pins.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f68 import kaggle_bundle as kb  # noqa: E402
from gates.f72 import run as f72  # noqa: E402
from opentsense import manifest  # noqa: E402

DRY = ROOT / "gates/f72/runs/dry/result.json"
CODE = kb.CODE + ["gates/f68/run.py", "gates/f68/kaggle_bundle.py", "gates/f71/dry/depth.py"]


def main():
    dry = f72.MODES["dry"]
    spent = set(kb.capture_files(dry["capture"], dry["programs"]))
    reads = [ROOT / p for p in json.loads(DRY.read_text(encoding="utf-8"))["inputs_sha256"]]
    files = [f for f in reads if f not in spent] + list(kb.capture_files(f72.MODES["gated"]["capture"], f72.PROGRAMS))
    kb.CODE = CODE
    files += list(kb.code_files())
    files = [f for f in files if f != ROOT / "gates/f72/run.py"]
    out = {f.relative_to(ROOT).as_posix(): manifest.file_sha256(str(f)) for f in files}
    manifest.write_json(dict(sorted(out.items())), str(f72.PINS))
    print(len(out), "pins; sha256", manifest.file_sha256(str(f72.PINS)))


if __name__ == "__main__":
    main()
