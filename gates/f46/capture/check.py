"""F46 capture check: G81b's per-program capture checks (evaluate.py a, b, in-loop) on a gates/f46/capture run.

Per program, all must hold:
  - the windowed run verifies (result=00000000, done=1);
  - 20 windows, each between that run's start and stop markers (start <= w, w + 1000 <= stop);
  - one wNNN.vcd per window and no raw_*.vcd left behind (rename failures);
  - one power/wNNN.txt per window with OpenSTA's Total line and annotated fraction >= 0.99 (G81b bar b).
Prints one line per program and exits 1 if any check fails.
Usage: check.py <run dir>
"""
import re
import sys
from pathlib import Path

from opentsense.power import maps

PROGRAMS = ("cubic", "minver", "nbody", "primecount", "st")
N_WIN, LEN, MIN_ANN = 20, 1000, 0.99
RESULT = re.compile(r"RESULT result=(\w+) done=(\d+) done_cycle=-?\d+ start=(-?\d+) stop=(-?\d+)")
TOTAL = re.compile(r"^Total\s+[-+0-9.eE]+", re.MULTILINE)


def check_program(run, p):
    """List of failure strings for program p (empty when every check holds)."""
    d = run / p
    starts = [int(v) for v in (run / "windows" / f"{p}.txt").read_text().split()]
    m = RESULT.search((d / "run.log").read_text(errors="replace")) if (d / "run.log").exists() else None
    fails = []
    if not m:
        return [f"{p}: no RESULT line"]
    res, done, s, e = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if res != "00000000" or done != 1:
        fails.append(f"result={res} done={done}")
    if len(starts) != N_WIN:
        fails.append(f"{len(starts)} windows")
    outside = [w for w in starts if not (s <= w and w + LEN <= e)]
    if outside:
        fails.append(f"windows outside loop [{s},{e}]: {outside}")
    if list(d.glob("raw_*.vcd")):
        fails.append("raw_*.vcd left (rename failed)")
    for i in range(len(starts)):
        if not (d / f"w{i:03d}.vcd").exists():
            fails.append(f"w{i:03d}.vcd missing")
            continue
        f = d / "power" / f"w{i:03d}.txt"
        txt = f.read_text(errors="replace") if f.exists() else ""
        ann = maps.read_annotation(f) if txt else None
        if not TOTAL.search(txt):
            fails.append(f"w{i:03d}: no power Total")
        elif not ann or ann[0] / (ann[0] + ann[1]) < MIN_ANN:
            fails.append(f"w{i:03d}: annotation {ann}")
    return fails


def main(run):
    run = Path(run)
    bad = 0
    for p in PROGRAMS:
        fails = check_program(run, p) if (run / "windows" / f"{p}.txt").exists() else ["no windows file"]
        bad += bool(fails)
        print(p, "OK" if not fails else "FAIL " + "; ".join(fails))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
