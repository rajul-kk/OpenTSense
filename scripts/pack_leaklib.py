"""Pack G92e's leakage(T) libraries into a local release folder with sha256 sums.

Usage: pack_leaklib.py <g92e run dir> <out dir>
Gzips each kit's lib/*.lib and leak_states.json, copies its record result.json, the datasheet and the kit's licence
notice, and writes SHA256SUMS over every packed file.
"""
import gzip
import hashlib
import shutil
import sys
from pathlib import Path

KITS = {"ihp": "Apache-2.0", "asap7": "BSD-3-Clause", "asap7_lvt": "BSD-3-Clause"}
HERE = Path(__file__).resolve().parent.parent
NOTICE = (b"/* Modified by OpenTSense (G92e): leakage_power values replaced by ngspice values at the temperature in this\n"
          b"   file's name, and cell_leakage_power rescaled from them; all other content is the shipped library's. */\n")


def main(run, out):
    out.mkdir(parents=True, exist_ok=False)
    for kit, lic in KITS.items():
        dst = out / kit
        dst.mkdir()
        for f in sorted((run / kit / "lib").glob("*.lib")) + [run / kit / "lib" / "leak_states.json"]:
            with open(f, "rb") as src, gzip.GzipFile(dst / (f.name + ".gz"), "wb", mtime=0) as gz:
                if f.suffix == ".lib":
                    gz.write(NOTICE)  # Apache-2.0 4(b): modified files carry a change notice
                shutil.copyfileobj(src, gz)
        shutil.copy(HERE / "gates/g92e/record" / kit / "result.json", dst / "g92e_result.json")
        shutil.copy(HERE / "docs/leaklib" / f"LICENSE-{lic}.txt", dst / "LICENSE.txt")
    shutil.copy(HERE / "docs/leaklib/DATASHEET.md", out / "DATASHEET.md")
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}"
             for p in sorted(out.rglob("*")) if p.is_file()]
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n", newline="\n")  # sha256sum -c rejects CRLF


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
