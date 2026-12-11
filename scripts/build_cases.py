"""Build a G109 v2 case set (g71 or seeded S2) with opentsense.bench.build and optionally compare it to a reference.

Usage: python scripts/build_cases.py <out.npz> --stack g71|s2 [--cpu-run <dir>] [--check <ref.npz>]
"""
import argparse
import collections
import json
import os
import sys
import tempfile

import numpy as np
import scipy.sparse as sp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import build  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.stack import model, to_pact  # noqa: E402

G84_SPLIT = os.path.join(ROOT, "gates/g84/dry/cases.json")
G84_SPLIT_SHA = "7cfeaae460fca0b0db4cf061c1328f41e0cb0889d8428bea2515212fbea34add"
CPU_RUN = os.path.join(ROOT, "gates/g81b/runs/g109-ibex-tt")
Loaded = collections.namedtuple("Loaded", "stack recipe box crop A src P0 F0")


def path(*p):
    return os.path.join(ROOT, *p)


def load_stack(name):
    """Loaded(stack, power recipe, box, crop, operator A, src layers, plumbing power, PACT fields) for g71 or s2."""
    if name == "g71":
        stack = model.load(path("configs/stacks/g71_3d.yaml"))
        nx, ny = stack.grid
        with tempfile.TemporaryDirectory() as td:
            _, src = to_pact.write(stack, {d.name: np.zeros((ny, nx)) for d in stack.dies}, td)
        Z, F = np.load(path("gates/g71/inputs/maps.npz")), np.load(path("gates/g71/runs/main/3d_fields.npz"))
        key = {"top": "tpu", "bot": "cpu"}
        tz = np.load(path("gates/g100/record/tpu-800/maps.npz"))
        recipe = build.g71_recipe(stack.grid, Z["act3"], {w: tz[w] for w in build.TPU_WORKLOADS})
        A = sp.load_npz(path("gates/g71/runs/main/3d/operator/pact.A.npz"))
        return Loaded(stack, recipe, (0, ny, 0, nx), False, A, src,
                      {d: Z[f"{key[d]}_s0"] for d in key}, {d: F[f"s0_{d}_pact"] for d in key})
    from gates.g93 import stacks
    op = path("gates/g109/runs/op-s2")
    with open(os.path.join(op, "meta.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    stack, P_nom = stacks.build("s2", meta["cell_um"])
    j0, j1, i0, i1 = stack.cells(stacks.powered(stack, stack.dies[0], P_nom)[0])
    box = (i0, i1, j0, j1)
    recipe = build.s2_recipe([d.name for d in stack.dies], stack.grid, P_nom, box)
    return Loaded(stack, recipe, box, True, sp.load_npz(os.path.join(op, "pact.A.npz")),
                  meta["src"], P_nom, dict(np.load(os.path.join(op, "ref.npz"))))


def load_cpu(cpu_run):
    """(cpu {program: (mean dynamic W, timeline)}, split_of, train programs) from a G81b run and G84's pinned split."""
    with open(os.path.join(cpu_run, "result.json"), encoding="utf-8") as fh:
        g81b = json.load(fh)["programs"]
    progs = sorted(p for p in g81b if p != "idle_pass1" and "dyn_W" in g81b[p])
    cpu = {p: (g81b[p]["dyn_W"]["mean"], np.loadtxt(os.path.join(cpu_run, p, "timeline.csv"), delimiter=",")[:, 1:])
           for p in progs}
    if manifest.file_sha256(G84_SPLIT) != G84_SPLIT_SHA:
        raise ValueError(f"{G84_SPLIT} is not G84's pinned split")
    with open(G84_SPLIT, encoding="utf-8") as fh:
        return (cpu, *build.split_from_pin(json.load(fh)["programs_by_split"], progs))


def main(out, stack_name, cpu_run, check=None):
    ld = load_stack(stack_name)
    stack = ld.stack
    dies, solve = build.make_solver(stack, ld.A, ld.src)
    T0 = solve([ld.P0])[0]
    plumb = {d: float(np.abs(T0[i] - ld.F0[d]).max()) for i, d in enumerate(dies)}
    print("plumbing vs PACT (max |dT| K):", plumb, flush=True)
    cpu, split_of, norm = load_cpu(cpu_run)
    rng = np.random.default_rng(build.SEED)
    powers, P_bins, meta = build.assemble(cpu, norm, rng, ld.recipe)
    print(f"{len(powers)} cases from {len(cpu)} programs; solving", flush=True)
    cs = build.finish(dies, stack.grid, solve, powers, P_bins, meta, split_of, rng, ld.box, ld.crop, stack.name,
                      float(stack.size_um[0] / stack.grid[0]))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cs.save(out)
    print(json.dumps({"sha256": cs.sha256(), "cases": cs.N, "plumbing_max_dT_K": plumb}), flush=True)
    if check:
        ref = CaseSet.load(check)
        diff = {}
        for k, v in sorted(ref.a.items()):
            mine = cs.a.get(k)
            if mine is None or mine.dtype != v.dtype or mine.shape != v.shape:
                diff[k] = "missing" if mine is None else f"{mine.dtype}{mine.shape} vs {v.dtype}{v.shape}"
            else:
                diff[k] = float(np.abs(mine.astype(float) - v.astype(float)).max()) if v.dtype.kind in "fiu" else int((mine != v).sum())
        same = cs.sha256() == ref.sha256()
        print(json.dumps({"ref_sha256": ref.sha256(), "identical": same, "diff": diff}), flush=True)
        if not same:
            sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    ap.add_argument("--stack", choices=("g71", "s2"), default="g71")
    ap.add_argument("--cpu-run", default=CPU_RUN, help="G81b run; default G109's Ibex TT run (make_cases.py's own default differs)")
    ap.add_argument("--check")
    a = ap.parse_args()
    main(a.out, a.stack, a.cpu_run, a.check)
