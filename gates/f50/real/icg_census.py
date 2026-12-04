"""F50 part (b): census of the clock gates in a Yosys/ORFS netlist.

Counts ICG instances, how each one's SE and ENA pins are driven, and how many flops sit under a gated clock
(flop CLK pin on an ICG's GCLK net, directly or through clock buffers/inverters).
Usage: python gates/f50/real/icg_census.py <netlist.v> [out.json]
"""
import json
import re
import sys
from collections import Counter

STMT = re.compile(r"^\s*(\w+)\s+(\\?\S+)\s*\((.*)\)\s*$", re.DOTALL)
PIN = re.compile(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)")
BUF = re.compile(r"^(BUF|INV|CKINV|HB\d)")


def instances(text):
    """(cell, name, {pin: net}) for every cell instance in the netlist body."""
    for stmt in re.sub(r"\(\*.*?\*\)", "", text, flags=re.DOTALL).split(";"):  # drop (* attributes *) first
        m = STMT.match(stmt)
        if not m:
            continue
        cell, name, pins = m.groups()
        if cell in ("module", "input", "output", "wire", "assign", "inout", "reg"):
            continue
        yield cell, name, dict(PIN.findall(pins))


def census(text):
    insts = list(instances(text))
    icg = [(n, p) for c, n, p in insts if c.startswith("ICG")]
    flops = [(c, n, p) for c, n, p in insts if c.startswith("DFF")]
    gclk = {p.get("GCLK") for _, p in icg}
    # follow clock buffers/inverters below each gated clock net
    drivers = {}
    for c, n, p in insts:
        if BUF.match(c) and "Y" in p and "A" in p:
            drivers[p["Y"]] = p["A"]

    def root(net, seen=0):
        while net in drivers and net not in gclk and seen < 64:
            net, seen = drivers[net], seen + 1
        return net

    under = Counter(root(p.get("CLK")) in gclk for _, _, p in flops)
    fanout = Counter(root(p.get("CLK")) for _, _, p in flops if root(p.get("CLK")) in gclk)
    return {
        "icg": len(icg),
        "icg_cells": dict(Counter(c for c, _, _ in insts if c.startswith("ICG"))),
        "se_nets": dict(Counter(p.get("SE", "<unconnected>") for _, p in icg)),
        "ena_unconnected": sum("ENA" not in p for _, p in icg),
        "flops": len(flops),
        "flops_gated": under[True],
        "flops_free": under[False],
        "gated_nets": len(fanout),
        "fanout_sorted": sorted(fanout.values()),
    }


def main(path, out=None):
    with open(path) as fh:
        r = census(fh.read())
    s = json.dumps(r, indent=1)
    print(s)
    if out:
        with open(out, "w", newline="\n") as fh:
            fh.write(s + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
