"""F50 part (b): is one window's OpenSTA power report complete? Exit 0 if so, 1 (with the reason) if not.

Complete = a Total line, every placed instance of the layout listed, positive placed power, and OpenSTA's annotated
pin count equal to the expected one (every window of the gated netlist annotates the same pins). capture.sh calls this
before deleting the window's VCD, so a truncated or unannotated report never costs the only copy of its activity.
Prints nothing on success and never prints a power value (test windows stay unread until the scoring run).
Usage: python gates/f50/real/check_power.py <ibex_loc.csv> <power.txt> <expected annotated pins>
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense.power import maps

ANNOTATED = re.compile(r"^Annotated (\d+) pin activities", re.MULTILINE)


def problem(loc, power_file, expected_annotated):
    """None if the report is complete, else the reason."""
    text = Path(power_file).read_text(encoding="utf-8", errors="replace")
    if not re.search(r"^Total", text, re.MULTILINE):
        return "no Total line"
    ann = ANNOTATED.findall(text)
    if ann != [str(expected_annotated)]:
        return f"annotated pins {ann}, expected [{expected_annotated}]"
    _, pos = maps.read_locations(loc)
    inst, _ = maps.read_power(power_file)
    missing = [i for i in pos if i not in inst]
    if missing:
        return f"{len(missing)} placed instances missing, e.g. {missing[:2]}"
    if not sum(inst[i][3] for i in pos) > 0:
        return "no placed power"
    return None


if __name__ == "__main__":
    why = problem(sys.argv[1], sys.argv[2], int(sys.argv[3]))
    if why:
        print(f"{sys.argv[2]}: {why}")
    sys.exit(1 if why else 0)
