"""Screen every gate record manifest in a clean export: which referenced files are in it, with equal bytes, and which need Docker.

Usage: git archive HEAD | tar -x -C <dir>; python gates/f47/dry/screen.py <dir> > gates/f47/dry/screen.txt
"""
import collections
import glob
import hashlib
import json
import os
import sys
from pathlib import Path, PureWindowsPath

REPO = "opentsense"   # an absolute path is rebased from its first component with this name (the repo root)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def hash_maps(m):
    """Each flat path-or-name -> SHA-256 dict in a manifest, kept apart by field name."""
    return {k: v for k, v in m.items()
            if isinstance(v, dict) and v and all(isinstance(x, str) and len(x) == 64 for x in v.values())}


def locate(root, key):
    """The file a manifest key names inside the export, 'external' for an absolute path outside the repo, or None for a bare name."""
    parts = PureWindowsPath(key).parts
    if PureWindowsPath(key).is_absolute() or key.startswith("/"):
        if REPO not in parts:
            return "external"
        parts = parts[parts.index(REPO) + 1:]
    elif len(parts) < 2:
        return None
    if len(parts) > 2 and not Path(root, parts[0]).is_dir():
        parts = parts[1:]   # a design prefix (ibex/, tpu/) on a repo path
    return Path(root, *parts)


def main(root):
    kinds = collections.Counter()
    for mf in sorted(glob.glob(f"{root}/gates/**/record/**/manifest.json", recursive=True)):
        counts = {"refs": 0, "unchecked": 0, "external": 0, "missing": 0, "differ": 0, "eol_only": 0}
        m = json.loads(Path(mf).read_text(encoding="utf-8"))
        for mp in hash_maps(m).values():
            for key, h in mp.items():
                counts["refs"] += 1
                f = locate(root, key)
                if f is None or f == "external":
                    counts["unchecked" if f is None else "external"] += 1
                elif not f.is_file():
                    counts["missing"] += 1
                    rel = f.relative_to(root).parts
                    kinds["gates/*/runs/" if rel[0] == "gates" and rel[2:3] == ("runs",) else rel[0] + "/"] += 1
                elif sha(b := f.read_bytes()) != h:
                    counts["differ"] += 1
                    counts["eol_only"] += sha(b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")) == h
        docker = int(bool(m.get("image") or m.get("orfs_image")))
        rel = os.path.relpath(mf, root).replace(os.sep, "/")
        print(f"{rel:52s} " + " ".join(f"{k}={v:3d}" for k, v in counts.items()) + f" docker={docker}")
    print("missing by place: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()))


if __name__ == "__main__":
    main(sys.argv[1])
