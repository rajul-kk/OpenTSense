"""F68's Kaggle inputs. `pins` writes gates/f68/pins.json: sha256 of every code and data file the gated run reads
(the dry run's reads with F46's capture swapped for f68-v1's, plus the code closure; run.py is pinned by the kernel).
`stage` copies those files, the dry run's reads and the kernel to <stage dir>/opentsense with bundle.sha256.json.
Usage (opentsense/): python gates/f68/kaggle_bundle.py pins | stage <stage dir> <dataset slug>
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import build_cases as bc  # noqa: E402
from gates.f68 import run as f68  # noqa: E402
from opentsense import manifest  # noqa: E402

CODE = ["opentsense", "configs", "gates/f46/build_cases.py", "gates/f68/dry/layout2.py", "gates/g109/amend_cases.py",
        "gates/g110/run.py", "gates/g110/unseen.py", "gates/g84/make_cases.py", "gates/g93/stacks.py"]
DRY = ROOT / "gates/f68/dry/out/run_dry/result.json"


def capture_files(run, progs):
    for p in progs:
        yield run / "windows" / f"{p}.txt"
        yield run / p / "timeline.csv"
        yield from sorted((run / p / "power").glob("w*.txt"))


def code_files():
    for c in CODE:
        src = ROOT / c
        yield from (f for f in sorted(src.rglob("*")) if f.is_file() and "__pycache__" not in f.parts) if src.is_dir() else [src]


def dry_reads():
    return [ROOT / p for p in json.loads(DRY.read_text(encoding="utf-8"))["inputs_sha256"]]


def pins():
    f46 = set(capture_files(bc.F46_RUN, bc.F46_PROGRAMS))
    files = [f for f in dry_reads() if f not in f46] + list(capture_files(f68.MODES["gated"]["capture"], f68.PROGRAMS))
    files += list(code_files())
    out = {f.relative_to(ROOT).as_posix(): manifest.file_sha256(str(f)) for f in files}
    manifest.write_json(dict(sorted(out.items())), str(f68.PINS))
    print(len(out), "pins; sha256", manifest.file_sha256(str(f68.PINS)))


def stage(stage_dir, slug):
    dst = Path(stage_dir) / "opentsense"
    pinned = [ROOT / p for p in json.loads(f68.PINS.read_text(encoding="utf-8"))]
    files = set(pinned) | set(dry_reads()) | {f68.PINS, ROOT / "gates/f68/run.py", ROOT / "gates/f68/kaggle_kernel.py"}
    sha = {}
    for f in sorted(files):
        rel = f.relative_to(ROOT).as_posix()
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, dst / rel)
        sha[rel] = manifest.file_sha256(str(f))
    manifest.write_json(sha, str(dst / "gates/f68/bundle.sha256.json"))
    manifest.write_json({"title": slug, "id": f"rajulkabir/{slug}", "licenses": [{"name": "CC0-1.0"}]},
                        str(dst.parent / "dataset-metadata.json"))
    print(len(sha), "files staged")


if __name__ == "__main__":
    {"pins": pins, "stage": stage}[sys.argv[1]](*sys.argv[2:])
