"""F50 part (b) dry, step 5a: real clock-gated power per window against part (a)'s emulated levels (train/cal only).

For every window in both the real capture (gates/f50/real/runs/<run>) and part (a)'s dry records
(gates/f50/dry/gating-v2.jsonl, G109's ungated layout):
- real_W: sum of OpenSTA's per-instance total power on the gated layout (as part (a) sums ungated_W);
- ratios real/ungated, real/flop, real/tree, and where real lands: below tree, inside [tree, ungated], above ungated;
- map shape: Pearson r between the real 4 x 4 tile shares (gated layout's placement) and each arm's tile shares
  (G109 placement). The two dies differ in size and placement (A4), so r compares shape on a normalised grid only.
Per program: medians over its windows. Overall: medians over programs (each program counts once).
Usage: python gates/f50/real/compare_levels.py <run_id> <out.json> [program ...]   (default: every part (a) program)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense.power import maps

ARMS = ("ungated", "flop", "tree")
PART_A = ROOT / "gates/f50/dry/gating-v2.jsonl"
LOC = ROOT / "gates/f50/real/runs/layout/power/ibex_loc.csv"
SPLIT = ROOT / "gates/g84/dry/cases.json"


def shares(m):
    m = np.asarray(m, float).ravel()
    return m / m.sum()


def landing(real, lo, hi):
    return "below_tree" if real < lo else "above_ungated" if real > hi else "inside"


def icg_names():
    """Instance names of the gated layout's clock-gate cells (part (a)'s arms leave gate-cell power out)."""
    text = (LOC.parents[1] / "sim/ibex/netlist.v").read_text(encoding="utf-8")
    return set(re.findall(r"^\s*ICG\w+\s+(\S+)", text, re.MULTILINE))


def window_row(a, power_file, box, pos, icgs):
    inst, _ = maps.read_power(power_file)
    placed = {i: v for i, v in inst.items() if i in pos}   # placed (leaf) instances only, as part (a) sums its arms
    real_W = float(sum(v[3] for v in placed.values()))
    icg_W = float(sum(v[3] for i, v in placed.items() if i in icgs))
    real_map = maps.tile_map(placed, box, pos, (4, 4))[0]
    if len(placed) != len(pos):          # report truncated after its Total line, or a different layout
        sys.exit(f"{power_file}: {len(pos) - len(placed)} placed instances missing from the report")
    if not real_W > 0:
        sys.exit(f"{power_file}: no placed power")
    row = {"real_W": real_W, "icg_W": icg_W, "unplaced_W": float(sum(v[3] for i, v in inst.items() if i not in pos)),
           "landing": landing(real_W, a["tree_W"], a["ungated_W"]),
           "landing_without_icg": landing(real_W - icg_W, a["tree_W"], a["ungated_W"])}
    for arm in ARMS:
        row[f"real_over_{arm}"] = real_W / a[f"{arm}_W"]
        r = float(np.corrcoef(shares(real_map), shares(a[f"{arm}_map"]))[0, 1])
        if not np.isfinite(r):
            sys.exit(f"{power_file}: map correlation with {arm} is not finite")
        row[f"map_r_{arm}"] = r
    return row


LANDINGS = ("below_tree", "inside", "above_ungated")
COUNTS = ("landing", "landing_without_icg")


def summarise(rows):
    out = {k: float(np.median([r[k] for r in rows])) for k in rows[0] if k not in COUNTS}
    for c in COUNTS:
        out[f"{c}_counts"] = {s: sum(r[c] == s for r in rows) for s in LANDINGS}
    out["windows"] = len(rows)
    return out


def main():
    run, out_path = ROOT / "gates/f50/real/runs" / sys.argv[1], Path(sys.argv[2])
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    allowed = set(by["train"]) | set(by["cal"])
    recorded = (run / "inputs.sha256").read_text(encoding="utf-8")
    for f in (LOC, LOC.parents[1] / "sim/ibex/netlist.v"):   # the layout files must be the ones this run captured on
        if hashlib.sha256(f.read_bytes()).hexdigest() not in recorded:
            sys.exit(f"{f} differs from the one hashed in {run / 'inputs.sha256'}")
    box, pos = maps.read_locations(LOC)
    part_a = [json.loads(line) for line in PART_A.read_text(encoding="utf-8").splitlines()]
    keys = [(a["program"], a["window"]) for a in part_a]
    if len(set(keys)) != len(keys):
        sys.exit("duplicate (program, window) rows in part (a)'s records")
    known = {a["program"] for a in part_a}
    if not known <= allowed:
        sys.exit(f"refusing programs {sorted(known - allowed)} (train/cal only)")
    want = set(sys.argv[3:]) or known
    if not want <= known:
        sys.exit(f"programs not in part (a)'s records: {sorted(want - known)}")
    icgs = icg_names()
    per, missing, windows = {}, [], []
    for a in part_a:
        if a["program"] not in want:
            continue
        f = run / a["program"] / "power" / f"{a['window']}.txt"
        if not f.exists():
            missing.append(f"{a['program']}/{a['window']}")
            continue
        row = window_row(a, f, box, pos, icgs)
        per.setdefault(a["program"], []).append(row)
        windows.append({"program": a["program"], "window": a["window"], "real_W": row["real_W"],
                        "icg_W": row["icg_W"], **{f"{arm}_W": a[f"{arm}_W"] for arm in ARMS}})
    if missing:
        sys.exit(f"{len(missing)} part (a) windows have no real power file, e.g. {missing[:3]}")
    programs = {p: summarise(rows) for p, rows in sorted(per.items())}
    tallies = [f"{c}_counts" for c in COUNTS]
    overall = {k: float(np.median([s[k] for s in programs.values()]))
               for k in next(iter(programs.values())) if k not in (*tallies, "windows")}
    for t in tallies:
        overall[t] = {s: sum(p[t][s] for p in programs.values()) for s in LANDINGS}
    overall["windows"] = sum(p["windows"] for p in programs.values())
    overall["icg_cells"] = len(icgs)
    out = {"run": sys.argv[1], "part_a": str(PART_A.relative_to(ROOT)), "programs": programs, "overall": overall,
           "windows": windows}
    out_path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(overall, indent=1))


if __name__ == "__main__":
    main()
