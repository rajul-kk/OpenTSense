"""F50b: routed ICG Ibex vs G99's ungated Ibex at 1,400 ps, from ORFS's 6_report.json (no sim, no test data).
Usage: python gates/f50/real/compare_route.py <icg 6_report.json> <g99 6_report.json> <out json>"""
import json
import sys

KEYS = ("finish__timing__setup__ws", "finish__timing__hold__ws", "finish__timing__setup__tns",
        "finish__design__instance__area", "finish__design__instance__area__class:sequential_cell",
        "finish__design__instance__area__class:clock_gate_cell", "finish__design__instance__area__class:clock_buffer",
        "finish__design__instance__area__class:multi_input_combinational_cell", "finish__clock__skew__setup",
        "finish__power__total", "finish__power__internal__total", "finish__power__switching__total",
        "finish__power__leakage__total", "finish__design__die__area")


def main(icg, ref, out):
    with open(icg, encoding="utf-8") as f:
        a = json.load(f)
    with open(ref, encoding="utf-8") as f:
        b = json.load(f)
    rows = {k: {"icg": a.get(k), "g99": b.get(k)} for k in KEYS}
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"icg": icg, "g99": ref, "rows": rows}, f, indent=1)
    for k, v in rows.items():
        print(f"{k:70s} {v['icg']!s:>14} {v['g99']!s:>14}")


if __name__ == "__main__":
    main(*sys.argv[1:])
