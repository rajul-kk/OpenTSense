"""Dry exercise of gates/f60/evaluate.py main() end to end, without PDNSim: a synthetic run tree.

K = 1 is G97's own run directories (so parity holds); K = 3, 10, 30 are G97's voltages with every drop multiplied
by sqrt(K) (monotone and below K x squeeze(1), so those checks hold); each ir.log is G97's plus the SCALED lines
for K; inputs.sha256 is written as run.sh writes it. No number from this tree is a gated number: the drops are made
up. It shows that main() runs, that each check reads what it should, and what verdict a tree like this gets.

Usage (repo root): python gates/f60/dry/exercise.py <out dir outside the repo>
"""
import math
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.f60 import evaluate as f60  # noqa: E402
from opentsense import manifest  # noqa: E402

VDD = 0.7


def scale_csv(src, dst, net, f):
    with open(src) as a, open(dst, "w") as b:
        b.write(a.readline())
        for line in a:
            *head, v = line.rstrip("\n").split(",")
            v = float(v)
            v = VDD - f * (VDD - v) if net == "VDD" else f * v
            b.write(",".join(head + [f"{v:.6f}"]) + "\n")


def main(out):
    if os.path.exists(out):
        raise SystemExit(f"{out} exists; not overwritten")
    for design in ("ibex", "tpu"):
        tag, windows = f60.g97.DESIGNS[design]
        layout = f"../../_build/g99/asap7-{tag}/results/asap7/{design}/base"
        for k in f60.KS:
            f = math.sqrt(k)
            log = "".join(f"SCALED {n} {r!r} -> {r * (k if int(n[1]) <= 3 else f)!r}\n" for n, r in f60.TECH_R.items())
            for w in windows:
                src, d = os.path.join(ROOT, f60.G97_RUNS[design], w), os.path.join(out, design, f"k{k}", w)
                os.makedirs(d)
                for name in os.listdir(src):
                    if name.startswith("v_") and k != 1:
                        scale_csv(os.path.join(src, name), os.path.join(d, name), name.split("_")[1], f)
                    elif name != "ir.log":
                        shutil.copy(os.path.join(src, name), d)
                open(os.path.join(d, "ir.log"), "w").write(log + open(os.path.join(src, "ir.log")).read())
                paths = ["gates/f60/ir_scaled.tcl", "gates/f60/run.sh", "gates/g96/dry/load_routed.tcl",
                         "docker/versions.env"] + [f"{layout}/6_final.{e}" for e in ("odb", "sdc", "spef")]
                paths.append(f"gates/g100/runs/{tag}/sim/{design}/{w}.vcd")
                with open(os.path.join(d, "inputs.sha256"), "w") as h:
                    h.writelines(f"{manifest.file_sha256(os.path.join(ROOT, p))}  {p}\n" for p in paths)
    f60.main(out)


if __name__ == "__main__":
    main(sys.argv[1])
