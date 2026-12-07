"""F55 dry: per-macro SRAM reads and writes from G52's gate-level cva6 VCDs (Icarus, 1 ps).

An access is a rising edge of the macro's own `clk` with `ce_in` high, sampled from the values held before that time
step (fakeram7: ce_in and we_in active high; we_in high = write). Usage: python counts.py <vcd> <out.json>
"""
import json
import sys

PORTS = ("clk", "ce_in", "we_in")


def header(f):
    """Each macro wrapper scope -> {port: id}; stops after $enddefinitions."""
    macros, cur = {}, None
    for line in f:
        t = line.split()
        if not t:
            continue
        if t[0] == "$scope":
            name = t[2]
            cur = name if name.endswith((".i_tc_sram_wrapper", ".ram_i")) else None
            if cur:
                macros[cur] = {}
        elif t[0] == "$upscope":
            cur = None
        elif t[0] == "$var" and cur and t[4] in PORTS:
            macros[cur][t[4]] = t[3]
        elif t[0] == "$enddefinitions":
            return macros
    raise ValueError("no $enddefinitions")


def count(path):
    with open(path, encoding="ascii", errors="replace") as f:
        macros = header(f)
        assert len(macros) == 8 and all(set(m) == set(PORTS) for m in macros.values()), macros
        ids = {i for m in macros.values() for i in m.values()}
        held, new = {i: "x" for i in ids}, {}
        clks = {m["clk"] for m in macros.values()}
        n = {k: {"reads": 0, "writes": 0, "x_enable": 0} for k in macros}
        edges = dict.fromkeys(clks, 0)
        t0 = t1 = None

        def step():
            for c in clks:
                if held[c] == "0" and new.get(c) == "1":
                    edges[c] += 1
                    for k, m in macros.items():
                        if m["clk"] != c:
                            continue
                        ce, we = held[m["ce_in"]], held[m["we_in"]]
                        if ce == "1":
                            n[k]["writes" if we == "1" else "reads"] += 1
                            n[k]["x_enable"] += we not in "01"
                        elif ce != "0":
                            n[k]["x_enable"] += 1
            held.update(new)
            new.clear()

        for line in f:
            c = line[:1]
            if c == "#":
                step()
                t = int(line[1:])
                t0 = t if t0 is None else t0
                t1 = t
            elif c in "01xzXZ":
                i = line[1:].rstrip("\n")
                if i in ids:
                    new[i] = c.lower()
        step()
    return {"vcd": path, "t_first_ps": t0, "t_last_ps": t1, "clk_rising": {k: edges[m["clk"]] for k, m in macros.items()},
            "macros": n}


if __name__ == "__main__":
    json.dump(count(sys.argv[1]), open(sys.argv[2], "w"), indent=1)
