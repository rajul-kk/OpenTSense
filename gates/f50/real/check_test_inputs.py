"""F50b, before registration (A26): load every gated-only input of the 4 test programs that exists before the sealed
capture, and check its shape. Reads metadata only: never a power value, never a score.

Per test program (G109's run, gates/g81b/runs/g109-ibex-tt):
  sw/<p>.hex      parses as Verilog hex (@addr lines and 8-digit words), non-empty;
  windows/<p>.txt 20 integer start cycles, increasing, each window [start, start+1000) inside [start, stop) of the run;
  <p>/run.log     exactly one RESULT line with result=00000000, done=1 and cycles < MAX (capture.sh's 6,000,000);
  <p>/timeline.csv parses as integer rows of equal width;
and gating-test.jsonl (part (a)'s sealed test rows) has exactly the (program, window) keys w000..w019 of these files,
read by key only. Writes gates/f50/real/dry/test-inputs.json; exits 1 if any check fails.
Usage (from opentsense/): python gates/f50/real/check_test_inputs.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
G = ROOT / "gates/g81b/runs/g109-ibex-tt"
GATING_TEST = ROOT / "gates/f50/runs/gated/gating-test.jsonl"
OUT = ROOT / "gates/f50/real/dry/test-inputs.json"
MAX, WIN, N_WIN = 6_000_000, 1000, 20
HEX_LINE = re.compile(r"^(@[0-9A-Fa-f]+|[0-9A-Fa-f]{8})$")
RESULT = re.compile(r"^RESULT result=(\S+) done=(\d) done_cycle=(\d+) start=(\d+) stop=(\d+) cycles=(\d+)$", re.MULTILINE)


def check_program(p):
    """Problems (list of str) and facts for one test program."""
    bad, facts = [], {}
    hex_lines = [s.strip() for s in (G / "sw" / f"{p}.hex").read_text().splitlines() if s.strip()]
    words = sum(1 for s in hex_lines if not s.startswith("@"))
    if not words or not all(HEX_LINE.match(s) for s in hex_lines):
        bad.append("hex does not parse")
    results = RESULT.findall((G / p / "run.log").read_text(errors="replace"))
    if len(results) != 1:
        bad.append(f"{len(results)} RESULT lines")
        return bad, facts
    res, done, _, start, stop, cycles = results[0]
    start, stop, cycles = int(start), int(stop), int(cycles)
    if res != "00000000" or done != "1" or not cycles < MAX:
        bad.append(f"RESULT result={res} done={done} cycles={cycles}")
    wins = [int(s) for s in (G / "windows" / f"{p}.txt").read_text().split()]
    if len(wins) != N_WIN or wins != sorted(set(wins)) or wins[0] < start or wins[-1] + WIN > stop:
        bad.append(f"windows {len(wins)}, first {wins[:1]}, last {wins[-1:]}, run [{start}, {stop})")
    rows = [line.split(",") for line in (G / p / "timeline.csv").read_text().splitlines() if line.strip()]
    if not rows or len({len(r) for r in rows}) != 1 or not all(v.lstrip("-").isdigit() for r in rows for v in r):
        bad.append("timeline.csv does not parse as equal-width integer rows")
    facts = {"hex_words": words, "cycles": cycles, "windows": len(wins), "timeline_rows": len(rows)}
    return bad, facts


def main():
    by = json.loads((ROOT / "gates/g84/dry/cases.json").read_text(encoding="utf-8"))["programs_by_split"]
    test = sorted(by["test"])
    report, ok = {"programs": {}}, True
    for p in test:
        bad, facts = check_program(p)
        report["programs"][p] = {"problems": bad, **facts}
        ok &= not bad
    keys = []
    with GATING_TEST.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            keys.append((row["program"], row["window"]))
    want = [(p, f"w{i:03d}") for p in test for i in range(N_WIN)]
    key_ok = len(keys) == len(set(keys)) and sorted(keys) == want
    report["gating_test_keys"] = {"rows": len(keys), "match": key_ok}
    ok &= key_ok
    report["ok"] = ok
    OUT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
