"""Freeze F55's reviewed inputs and build hashes from a clean dry-check record into gates/f55/pins.json.

pins.inputs: every file the dry check hashed at its start (F55's code, dry records, parents' code and data, loaded
modules); a gated run must start with the same hashes. pins.builds: each arm's case-set sha256 (g75 = G109's).
pins.cacti: provenance of the CACTI records that run.py reads (image id, binary and 22 nm tech-file sha256 inside it),
measured here; run.py enforces the records themselves through pins.inputs.
Usage (opentsense/): python gates/f55/dry/make_pins.py <dry record dir>
"""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from gates.f55 import run as f55  # noqa: E402
from opentsense import manifest  # noqa: E402

IMAGE = f55.CACTI_IMAGE


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=True).stdout.strip()


def main(rec):
    s = json.load(open(os.path.join(rec, "scores.json")))
    pre = f55.prechecks(s)
    if s["dry_check"] is not True or "aborted" in s or not all(v is True for v in pre.values()) \
            or s["inputs_sha256_start"] != s["inputs_sha256_end"] or not f55.score_parity_ok(s["g75_vs_g110_max_abs_diff"]) \
            or not f55.arrays_parity_ok(s["g75_arrays_vs_g110_max_abs_diff"]):
        raise SystemExit("not a clean dry-check record")
    stale = {p: v for p, v in s["inputs_sha256_start"].items() if manifest.file_sha256(os.path.join(ROOT, p)) != v}
    if stale:
        raise SystemExit(f"files changed since the dry check: {sorted(stale)}")
    crlf = [p for p in s["inputs_sha256_start"] if not p.endswith(".npz") and b"\r\n" in open(os.path.join(ROOT, p), "rb").read()]
    if crlf:   # .gitattributes commits text as LF: a CRLF file would hash differently once checked out
        raise SystemExit(f"CRLF in pinned text inputs: {crlf}")
    sums = docker("run", "--rm", "--entrypoint", "sh", IMAGE, "-c",
                  "cd /opt/cacti && sha256sum cacti tech_params/22nm.dat").split()
    pins = {"from_record": os.path.relpath(rec, ROOT).replace(os.sep, "/"),
            "inputs": dict(sorted(s["inputs_sha256_start"].items())),
            "builds": {a: b["sha256"] for a, b in s["builds"].items()},
            "versions": s["versions"],
            "cacti": {"image": IMAGE, "image_id": docker("image", "inspect", IMAGE, "--format", "{{.Id}}"),
                      "binary_sha256": sums[0], "tech_22nm_sha256": sums[2]}}
    with open(os.path.join(ROOT, f55.PINS), "w", newline="\n") as fh:   # LF, as git commits it
        json.dump(pins, fh, indent=1)
    print(f55.PINS, len(pins["inputs"]), "inputs,", len(pins["builds"]), "builds")


if __name__ == "__main__":
    main(sys.argv[1])
