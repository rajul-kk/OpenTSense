"""F55 dry: CACTI 7 per-access energy and leakage for cva6's four fakeram7 geometries, three ITRS cell types, 22 nm.

Every config is `cacti_stock.cfg` (CACTI's shipped cache.cfg) with only the lines in EDIT changed; hand-written configs
that omit its trailing options crash CACTI. Words x bits -> size = words x block bytes, block = bits rounded up to a
power-of-two number of bytes (25 and 28 bits -> 4 B); `bit_ratio` = bits / (8 x block) is reported, not applied.
Usage (repo root): python gates/f55/dry/cacti_sweep.py gates/f55/dry/out/cacti.json
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = "opentsense:f55-cacti"
GEOMS = {"fakeram7_64x256": (64, 256), "fakeram7_128x64": (128, 64), "fakeram7_64x25": (64, 25), "fakeram7_64x28": (64, 28)}
CELLS = ("itrs-hp", "itrs-lstp", "itrs-lop")
TECH_UM, TEMP_K = 0.022, 360
OUT = {"read_nJ": r"Total dynamic read energy per access \(nJ\): (\S+)",
       "write_nJ": r"Total dynamic write energy per access \(nJ\): (\S+)",
       "leak_mW": r"Total leakage power of a bank \(mW\): (\S+)",
       "gate_leak_mW": r"Total gate leakage power of a bank \(mW\): (\S+)",
       "access_ns": r"Access time \(ns\): (\S+)",
       "area_mm2": r"Cache height x width \(mm\): (\S+) x (\S+)"}


def block_bytes(bits):
    b = 1
    while 8 * b < bits:
        b *= 2
    return b


def config(stock, words, bits, cell):
    blk = block_bytes(bits)
    edit = {"-size (bytes)": f"-size (bytes) {words * blk}",
            "-block size (bytes)": f"-block size (bytes) {blk}",
            "-associativity": "-associativity 1",
            "-technology (u)": f"-technology (u) {TECH_UM}",
            "-operating temperature (K)": f"-operating temperature (K) {TEMP_K}",
            "-cache type": '-cache type "ram"',
            "-output/input bus width": f"-output/input bus width {8 * blk}",
            "-Add ECC": '-Add ECC - "false"',
            "-Core count": "-Core count 1",
            "-Cache level (L2/L3)": '-Cache level (L2/L3) - "L2"',
            "-Data array cell type": f'-Data array cell type - "{cell}"',
            "-Data array peripheral type": f'-Data array peripheral type - "{cell}"',
            "-Tag array cell type": f'-Tag array cell type - "{cell}"',
            "-Tag array peripheral type": f'-Tag array peripheral type - "{cell}"'}
    lines, seen = [], set()
    for line in stock.splitlines():
        key = next((k for k in edit if line.startswith(k + " ") or line.startswith(k + "\t")), None)
        lines.append(edit[key] if key else line)
        seen.add(key)
    assert seen >= set(edit), set(edit) - seen
    return "\n".join(lines) + "\n", blk


def parse(text):
    r = {}
    for k, pat in OUT.items():
        m = re.search(pat, text)
        r[k] = None if m is None else (float(m.group(1)) * float(m.group(2)) if k == "area_mm2" else float(m.group(1)))
    return r


def main(out):
    stock = open(os.path.join(HERE, "cacti_stock.cfg"), encoding="utf-8").read()
    work = os.path.join(os.path.dirname(os.path.abspath(out)), "cacti_cfg")
    os.makedirs(work, exist_ok=True)
    res = {"image": IMAGE, "tech_um": TECH_UM, "temp_K": TEMP_K, "runs": {}}
    for name, (words, bits) in GEOMS.items():
        for cell in CELLS:
            text, blk = config(stock, words, bits, cell)
            tag = f"{name}_{cell}"
            open(os.path.join(work, tag + ".cfg"), "w", encoding="utf-8", newline="\n").write(text)
            p = subprocess.run(["docker", "run", "--rm", "-v", f"{work}:/p", IMAGE, "-infile", f"/p/{tag}.cfg"],
                               capture_output=True, text=True, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
            open(os.path.join(work, tag + ".out"), "w", encoding="utf-8").write(p.stdout + p.stderr)
            r = parse(p.stdout)
            res["runs"][tag] = {"macro": name, "cell": cell, "words": words, "bits": bits, "block_B": blk,
                                "bit_ratio": bits / (8 * blk), "rc": p.returncode, **r}
            print(tag, p.returncode, r)
    json.dump(res, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
