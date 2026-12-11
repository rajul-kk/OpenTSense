"""Check a registration's pin table against the files on disk (text as LF bytes, files under runs/ raw); exit 1 on a mismatch.

Usage (from opentsense/): python scripts/check_pins.py <registration.md> [<copy>=<pinned path> ...]
"""
import hashlib
import re
import sys
from pathlib import Path


def digest(f, b):
    if "/runs/" not in f and f.endswith((".py", ".md", ".yaml", ".json")):
        b = b.replace(b"\r\n", b"\n")
    return hashlib.sha256(b).hexdigest()


def main(reg, copies):
    rows = [ln.strip() for ln in Path(reg).read_text(encoding="utf-8").splitlines() if ln.lstrip().startswith("| `")]
    found = [re.fullmatch(r"\| `([^`]+)` \| ([0-9a-f]{64}) \|", r) for r in rows]
    pins = dict(m.groups() for m in found if m)
    if not all(found) or len(pins) != len(rows):
        print("malformed or duplicate pin row")
        return 1
    checks = [(f, f) for f in pins] + [tuple(c.split("=", 1)) for c in copies]
    bad = [f"{f} ({p})" for f, p in checks if not Path(f).is_file() or digest(p, Path(f).read_bytes()) != pins[p]]
    print(f"{len(checks) - len(bad)}/{len(checks)} pins ok" + "".join(f"\nMISMATCH {b}" for b in bad))
    return 1 if bad or not pins else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
