"""F50 dry, step 1: emulated clock gating on G109's Ibex windows (train/cal programs only).

Clock tree: walked down from the core clock net through buffers and inverters. Ibex's sleep gate (an AND2 on the
clock with a latched enable) starts a gated domain; the rest is the free-running domain.

Per window, from the kept G81b VCD and OpenSTA's per-instance power:
- a_f: the share of cycles in which flop f's output changes (zero-delay: at most once per cycle);
- g_d: the share of cycles in which domain d's clock runs (1 for the free-running domain; for the gated domain,
  from the toggles of the gate's output net);
- u_c: the share of cycles in which some flop below clock cell c changes (counted cycle by cycle from the VCD);
- P_on per (cell type, domain): the clock-pin power of a flop clocked every cycle = (median internal power of that
  group's flops that never change) / g_d; fallbacks are counted in the output.
Arms (neither counts the gate cells' own power):
- `flop`: ideal per-flop, per-cycle gating: saving P_on (g_d - a_f), clamped to [0, the flop's internal power];
  the clock tree as routed;
- `tree`: `flop` plus a gate at every clock cell: each cell's internal + switching power scaled from duty g_d to u_c.
Outputs per window: totals for ungated / flop / tree, 4 x 4 region maps (G81b's grid) for each, and the checks.
Usage: python gates/f50/dry/gating.py [--gated] <out.jsonl> <program> [<program> ...]   (one JSON line per window;
resumes). Without --gated, test programs are refused; --gated is for F50's registered run only.
"""
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense.power import maps, vcdtoggle

RUN = ROOT / "gates/g81b/runs/g109-ibex-tt"
NETLIST = ROOT.parent.parent / "_build/g99/asap7-ibex-1400/results/asap7/ibex/base/6_final.v"
LOC = ROOT / "gates/g100/runs/ibex-1400/power/ibex_loc.csv"
SPLIT = ROOT / "gates/g84/dry/cases.json"
CLOCK_ROOT = "clk_i"
FREE = "free"
GRID = (4, 4)
INST = re.compile(r"^\s*(\w+)\s+(\\\S+|\w+)\s*\((.*?)\);", re.DOTALL | re.MULTILINE)
PIN = re.compile(r"\.(\w+)\(([^()]*)\)")


def norm(name):
    """Netlist instance name -> OpenSTA report name (escaped brackets, no leading backslash)."""
    name = name.removeprefix("\\")
    return name.replace("[", "\\[").replace("]", "\\]")


class Clock:
    """The clock tree of a flat netlist: flops, clock cells, domains and each cell's flops below."""

    def __init__(self, path=NETLIST, root=CLOCK_ROOT):
        cells = []
        for cell, name, body in INST.findall(path.read_text(encoding="utf-8")):
            cells.append((cell, norm(name), {p: n.strip() for p, n in PIN.findall(body)}))
        on_net = defaultdict(list)
        for c in cells:
            for p, n in c[2].items():
                if p not in ("Y", "QN", "Q"):
                    on_net[n].append((c, p))
        self.flops = {}                             # flop -> (cell type, clock net, output net)
        self.cells = {}                             # clock cell -> (input net, output net or None, domain)
        self.gate_net = None
        self.other_sinks = []
        parent = {}                                 # clock net -> clock cell driving it
        stack = [(root, FREE)]
        while stack:
            net, dom = stack.pop()
            for (cell, inst, pins), p in on_net[net]:
                if cell.startswith("DFF") and p == "CLK":
                    self.flops[inst] = (cell, net, pins.get("QN") or pins["Q"], dom)
                elif cell.startswith(("BUF", "INV", "CKINV")):
                    y = pins.get("Y")
                    self.cells[inst] = (net, y, dom)
                    if y:
                        parent[y] = inst
                        stack.append((y, dom))
                elif cell.startswith("AND2") and dom == FREE and self.gate_net is None:
                    self.gate_net = pins["Y"]               # the sleep gate: its output starts the gated domain
                    self.gate_inst = inst
                    stack.append((pins["Y"], "gated"))
                else:
                    self.other_sinks.append((inst, cell, p))
        self.parent = parent
        drv = {y: c for c, (_, y, _) in self.cells.items() if y}
        self.ancestors = {}                         # flop -> clock cells above it (load cells on its net included)
        loads = defaultdict(list)
        for c, (a, y, _) in self.cells.items():
            if not y:
                loads[a].append(c)
        for f, (_, net, _, _) in self.flops.items():
            up, n = list(loads[net]), net
            while n in drv:
                c = drv[n]
                up.append(c)
                n = self.cells[c][0]
                up.extend(x for x in loads[n] if x not in up)
            self.ancestors[f] = up


def duties(vcd, clock, name_id):
    """(cycles, a per flop, u per clock cell, gate-net toggles): one streaming pass over the VCD body.

    A clock cell is needed in a cycle (posedge timestamp) when any flop below it changes at that timestamp.
    """
    flops = list(clock.flops)
    fid = {name_id[clock.flops[f][2]]: i for i, f in enumerate(flops)}
    cidx = {c: i for i, c in enumerate(clock.cells)}
    anc = [np.array([cidx[c] for c in clock.ancestors[f]], dtype=np.int64) for f in flops]
    clk_id = name_id[CLOCK_ROOT]
    gate_id = name_id.get(clock.gate_net)
    a = np.zeros(len(flops), dtype=np.int64)
    u = np.zeros(len(cidx), dtype=np.int64)
    clk_toggles = gate_toggles = 0
    changed = []
    in_body = False
    stamps = 0                                      # the first timestamp holds the $dumpvars initial values: skipped

    def flush():
        if changed:
            idx = np.unique(np.concatenate([anc[i] for i in changed]))
            u[idx] += 1
            changed.clear()

    with open(vcd, "rb") as fh:
        for raw in fh:
            if not in_body:
                if raw.startswith(b"$enddefinitions"):
                    in_body = True
                continue
            c0 = raw[:1]
            if c0 == b"#":
                flush()
                stamps += 1
                continue
            if stamps < 2 or c0 not in (b"0", b"1"):
                continue
            vid = raw[1:].rstrip().decode()
            if vid == clk_id:
                clk_toggles += 1
            elif vid == gate_id:
                gate_toggles += 1
            else:
                i = fid.get(vid)
                if i is not None:
                    a[i] += 1
                    changed.append(i)
    flush()
    cyc = clk_toggles // 2
    return cyc, a, u, gate_toggles


def window(prog, w, clock, name_id, box, pos):
    inst, total = maps.read_power(RUN / prog / "power" / f"{w}.txt")
    cyc, a_cnt, u_cnt, gate_tog = duties(RUN / prog / f"{w}.vcd", clock, name_id)
    flops = list(clock.flops)
    a = {f: min(1.0, int(a_cnt[i]) / cyc) for i, f in enumerate(flops)}
    u = {c: min(1.0, int(u_cnt[i]) / cyc) for i, c in enumerate(clock.cells)}
    g = {FREE: 1.0, "gated": min(1.0, gate_tog / 2 / cyc)}
    # P_on per (cell, domain) from flops that never change, else a per-group fit intercept, else not gated
    groups = defaultdict(list)
    for f, (cell, _, _, dom) in clock.flops.items():
        groups[(cell, dom)].append(f)
    p_on, source = {}, defaultdict(int)
    for key, fs in groups.items():
        cell, dom = key
        if g[dom] == 0:
            p_on[key] = None
            continue
        idle = [inst[f][0] for f in fs if a[f] == 0.0]
        if idle:
            p_on[key], src = float(np.median(idle)) / g[dom], "idle_median"
        else:
            x, y = np.array([a[f] for f in fs]), np.array([inst[f][0] for f in fs])
            if len(fs) >= 3 and np.ptp(x) > 0:
                c0 = np.linalg.lstsq(np.c_[np.ones_like(x), x], y, rcond=None)[0][0]
                p_on[key], src = max(0.0, float(c0)) / g[dom], "fit"
            else:
                p_on[key], src = None, "not_gated"
        source[src] += len(fs)
    save_f = {}
    for f, (cell, _, _, dom) in clock.flops.items():
        P = p_on[(cell, dom)]
        save_f[f] = 0.0 if P is None else min(inst[f][0], max(0.0, P * (g[dom] - a[f])))
    save_t = {}
    for c, (_, _, dom) in clock.cells.items():
        if c in inst and g[dom] > 0:
            dyn = inst[c][0] + inst[c][1]
            save_t[c] = dyn * max(0.0, 1 - u[c] / g[dom])
    col = {"ungated": {}, "flop": {}, "tree": {}}
    for i, v in inst.items():
        if i not in pos:                            # placed (leaf) instances only, as G100's tile sums
            continue
        col["ungated"][i] = (v[3],)
        col["flop"][i] = (v[3] - save_f.get(i, 0.0),)
        col["tree"][i] = (v[3] - save_f.get(i, 0.0) - save_t.get(i, 0.0),)
    doms = sorted(g)
    out = {"program": prog, "window": w, "cycles": cyc, "design_total_W": total,
           "unplaced_W": float(sum(v[3] for i, v in inst.items() if i not in pos)),
           "g": g, "flops": len(flops), "flops_never_change": sum(1 for f in a if a[f] == 0.0),
           "flop_activity_mean": float(np.mean(list(a.values()))),
           "domain_flops": {d: sum(1 for x in clock.flops.values() if x[3] == d) for d in doms},
           "domain_flop_internal_W": {d: float(sum(inst[f][0] for f, x in clock.flops.items() if x[3] == d))
                                      for d in doms},
           "clock_cells": len(clock.cells), "clock_cells_dyn_W": float(sum(inst[c][0] + inst[c][1]
                                                                          for c in clock.cells if c in inst)),
           "p_on_source_flops": dict(source),
           "p_on_W": {f"{k[0]}|{k[1]}": v for k, v in p_on.items()},
           "u_mean": float(np.mean(list(u.values()))), "u_max": float(max(u.values()))}
    for arm, d in col.items():
        M, _ = maps.tile_map(d, box, pos, GRID, col=0)
        out[f"{arm}_W"] = float(sum(v[0] for v in d.values()))
        out[f"{arm}_map"] = M.ravel().tolist()
    return out


def main():
    sealed = sys.argv[1] == "--gated"               # F50's registered gated run only: test programs allowed
    args = sys.argv[2:] if sealed else sys.argv[1:]
    out_path, progs = Path(args[0]), args[1:]
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    allowed = set(by["train"]) | set(by["cal"]) | (set(by["test"]) if sealed else set())
    bad = [p for p in progs if p not in allowed]
    if bad:
        sys.exit(f"refusing non-train/cal programs: {bad}")
    done = set()
    if out_path.exists():
        done = {(r["program"], r["window"]) for r in map(json.loads, out_path.read_text(encoding="utf-8").splitlines())}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clock = Clock()
    print("flops", len(clock.flops), "clock cells", len(clock.cells), "gate net", clock.gate_net,
          "other clock sinks", clock.other_sinks, flush=True)
    box, pos = maps.read_locations(LOC)
    for prog in progs:
        vcds = sorted((RUN / prog).glob("w*.vcd"))
        name_id = {s.name.removeprefix("tb.dut."): s.id_code for s in vcdtoggle.parse_vcd_header(vcds[0])}
        missing = [x[2] for x in clock.flops.values() if x[2] not in name_id]
        if missing or CLOCK_ROOT not in name_id:
            sys.exit(f"{prog}: {len(missing)} flop output nets or the clock missing from the VCD")
        for v in vcds:
            if (prog, v.stem) in done:
                continue
            t0 = time.time()
            row = window(prog, v.stem, clock, name_id, box, pos)
            row["wall_s"] = round(time.time() - t0, 1)
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            print(prog, v.stem, row["wall_s"], "s", flush=True)


if __name__ == "__main__":
    main()
