"""F55 dry: per-macro SRAM power per window from access counts x CACTI energy + leakage, vs G75's fakeram lines.

P = (reads x E_read + writes x E_write) / T + leakage (incl. gate leakage), T = clock edges x 910 ps (G52's clock),
CACTI at 22 nm, unscaled (the 22 -> 7 nm factor is a bar-setters' choice; `scale` multiplies energy and leakage).
Usage (repo root): python gates/f55/dry/power.py
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PERIOD_S = 910e-12
G75 = os.path.join(HERE, "..", "..", "g75", "runs", "main", "power", "cva6_k{}.txt")
CELLS = ("itrs-hp", "itrs-lstp", "itrs-lop")
SCALES = (0.25, 0.5, 1.0)
CELL_OF = {"fakeram7_64x256": "data_sram.gen_techno_cut", "fakeram7_64x25": "tag_sram.gen_techno_cut",
           "fakeram7_128x64": "data_sram.ram_i", "fakeram7_64x28": "dir_sram.ram_i"}


def macro_type(inst):
    return next(m for m, key in CELL_OF.items() if key.split(".")[0] in inst and key.split(".")[1] in inst)


def g75_total(k):
    """Instance -> G75 total power (W) for the 8 macro lines (last column before the name)."""
    out = {}
    for line in open(G75.format(k), encoding="utf-8", errors="replace"):
        t = line.split()
        if len(t) == 5 and t[4].endswith(("i_tc_sram_wrapper", "ram_i")):
            out[t[4].replace("\\", "")] = float(t[3])
    return out


def window(c, g, cacti):
    """Per macro of one window: counts, G75 total and CACTI dynamic / leakage / total W per cell type."""
    assert len(g) == 8 and set(g) == set(c["macros"]), (sorted(g), sorted(c["macros"]))
    w = {}
    for inst, n in c["macros"].items():
        t = c["clk_rising"][inst] * PERIOD_S
        m = macro_type(inst)
        row = {"macro": m, "reads": n["reads"], "writes": n["writes"], "x_enable": n["x_enable"],
               "cycles": c["clk_rising"][inst], "g75_W": g[inst]}
        for cell in CELLS:
            r = cacti[f"{m}_{cell}"]
            dyn = (n["reads"] * r["read_nJ"] + n["writes"] * r["write_nJ"]) * 1e-9 / t
            leak = (r["leak_mW"] + r["gate_leak_mW"]) * 1e-3
            row[cell] = {"dyn_W": dyn, "leak_W": leak, "total_W": dyn + leak}
        w[inst] = row
    return w


def main():
    cacti = json.load(open(os.path.join(HERE, "out", "cacti.json")))["runs"]
    res = {"period_s": PERIOD_S, "scales": SCALES, "windows": {}}
    for k in range(5):
        c = json.load(open(os.path.join(HERE, "out", f"counts_k{k}.json")))
        res["windows"][f"k{k}"] = window(c, g75_total(k), cacti)
    json.dump(res, open(os.path.join(HERE, "out", "power.json"), "w"), indent=1)
    print("window  g75_sum_mW  " + "  ".join(f"{c}@{s}" for c in CELLS for s in SCALES))
    for k, w in res["windows"].items():
        g = sum(r["g75_W"] for r in w.values()) * 1e3
        vals = [sum(r[c]["total_W"] for r in w.values()) * 1e3 * s for c in CELLS for s in SCALES]
        print(f"{k:6s}  {g:9.3f}  " + "  ".join(f"{v:8.3f}" for v in vals))
    print("\nper macro, k0, itrs-hp unscaled (mW): inst  reads writes  g75  dyn  leak")
    for inst, r in res["windows"]["k0"].items():
        print(f"  {re.sub(r'.*cache_subsystem.', '', inst)[:60]:60s} {r['reads']:4d} {r['writes']:3d} "
              f"{r['g75_W'] * 1e3:6.3f} {r['itrs-hp']['dyn_W'] * 1e3:6.3f} {r['itrs-hp']['leak_W'] * 1e3:6.3f}")


if __name__ == "__main__":
    main()
