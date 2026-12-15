"""F74 fresh tier, stage 1 (draft "What the tier holds"): fresh-workload and fresh-hotspot (G71, with G109's g71
train rows) and fresh-stack (f74_fresh, with G109's train power maps re-solved on it), each read by one fresh chip per
G102 profile -> <out>/<tag>_<profile>.npz plus <out>/build.json.

Reuses F46's recipe unchanged (gates/f46/build_cases.py, pinned by F51/F68/F72): it must first reproduce G109's g71
case set. Test temperatures go to the .npz only; nothing is scored or printed.
Usage (from opentsense/): python gates/f74/build.py <out dir>
"""
import sys
import time
from pathlib import Path
from unittest import mock

import numpy as np
import scipy.sparse as sp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import build_cases as f46
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.readings import read_chip
from opentsense.stack import model
from opentsense.thermal import native

RUN = ROOT / "gates/f51/capture/runs/f74-v2"   # f74-v1 with select re-windowed (F51 rewindow.sh)
FRESH_STACK = ROOT / "configs/stacks/f74_fresh.yaml"
FRESH_OP = ROOT / "gates/f74/runs/op-f74_fresh"           # gates/f74/capture_op.py
PROGRAMS = ("stb_perlin", "fdct", "whetstone", "strstr", "select", "nettle-des", "nettle-cast128", "expint")
CASE_SEED, CHIP_SEED = 7401, 7403
PROFILES = ("ideal_gauss", "bjt_trimmed", "ring_osc", "dts_1c")
ZONES = [(zr, zc) for zr in range(2) for zc in range(4)]   # F46's 4 x 2 zones of 5 x 10 cells, transposed
ZONE_H, ZONE_W = 10, 5


def with_train(test, base):
    """G109's train rows followed by the fresh test rows; shared arrays must be equal."""
    tr, n = base.idx("train"), base.N
    a = {}
    for k, v in base.a.items():
        if np.ndim(v) and v.shape[0] == n and k != "R":
            a[k] = np.concatenate([v[tr], test.a[k]])
        elif not np.array_equal(v, test.a[k]):
            raise SystemExit(f"{k} differs between G109's g71 set and the fresh rows")
        else:
            a[k] = v
    return CaseSet(a)


def fresh_context(ctx, hashed):
    """G71's context on the fresh stack: same grid, footprint, sensors and maps; its own operator, R and plumbing."""
    st = model.load(hashed(FRESH_STACK))
    solve = native.solver(st, sp.load_npz(hashed(FRESH_OP / "pact.A.npz")))
    Z, ref = np.load(hashed(f46.ROOT / "gates/g71/inputs/maps.npz")), np.load(hashed(FRESH_OP / "ref.npz"))
    T0 = solve([{"top": Z["tpu_s0"], "bot": Z["cpu_s0"]}])[0]
    plumb = {d: float(np.abs(T0[i] - ref[d]).max()) for i, d in enumerate(ctx["dies"])}
    nx, ny = st.grid                                 # basis as G109's (amend_cases._g71_common): one unit-sum bin each
    basis = []
    for d in ctx["dies"]:
        for r, c in f46.mc.bin_slices(0, ny, 0, nx):
            M = np.zeros((ny, nx))
            M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in ctx["dies"]})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])
    return dict(ctx, stack=st, solve=solve, R=R, plumb=plumb)


def main(out_dir):
    t0 = time.perf_counter()
    out = Path(out_dir)
    sha = {}

    def hashed(path):
        sha[str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")] = manifest.file_sha256(path)
        return path

    hashed(__file__)
    g109 = f46.g109_inputs(hashed)
    ctx = f46.g71_context(hashed)
    checks = {"dyn_reader_reproduces_g109": f46.check_dyn_reader(hashed),
              "recipe_reproduces_g109": f46.check_reproduces_g109(ctx, g109), "plumbing_K": ctx["plumb"]}
    if max(ctx["plumb"].values()) > f46.PLUMB_K:
        sys.exit(f"plumbing {ctx['plumb']} K above {f46.PLUMB_K} K")
    dyn = {p: f46.dyn_mean(RUN, p, hashed) for p in PROGRAMS}
    tl = {p: f46.timeline(RUN, p, hashed) for p in PROGRAMS}
    base = CaseSet.load(hashed(f46.G109_CASES["g71"]))

    rng = np.random.default_rng(CASE_SEED)
    powers, P_bins, meta = f46.workload_powers(ctx, PROGRAMS, dyn, tl, g109[4], rng)
    tags = {"fresh-workload": f46.case_set(ctx, powers, P_bins, meta, rng, "test", "fresh-workload")}
    rng = np.random.default_rng((CASE_SEED, 1))
    with mock.patch.multiple(f46, ZONES=ZONES, ZONE_H=ZONE_H, ZONE_W=ZONE_W):
        powers, P_bins, meta = f46.hotspot_powers(ctx, rng)
    tags["fresh-hotspot"] = f46.case_set(ctx, powers, P_bins, meta, rng, "test", "fresh-hotspot")

    fresh = fresh_context(ctx, hashed)
    checks["fresh_plumbing_K"] = fresh["plumb"]
    if max(fresh["plumb"].values()) > f46.PLUMB_K:
        sys.exit(f"fresh-stack plumbing {fresh['plumb']} K above {f46.PLUMB_K} K")
    progs, dyn_g, tl_g, split_of, med = g109
    rng = np.random.default_rng(f46.mc.SEED)        # G109's own draws: its train power maps, re-solved
    powers, P_bins, meta = f46.workload_powers(fresh, progs, dyn_g, tl_g, med, rng)
    if not np.array_equal(np.array(P_bins, np.float32), base.P):
        sys.exit("fresh-stack train power maps differ from G109's")
    bases = {"fresh-stack": f46.case_set(fresh, powers, P_bins, meta, rng, [split_of[m[0]] for m in meta], base.tag)}
    rng = np.random.default_rng(CASE_SEED)          # the fresh-workload maps, on the fresh stack
    powers, P_bins, meta = f46.workload_powers(fresh, PROGRAMS, dyn, tl, med, rng)
    tags["fresh-stack"] = f46.case_set(fresh, powers, P_bins, meta, rng, "test", "fresh-stack")

    built = {}
    out.mkdir(parents=True, exist_ok=True)
    for tag, test in tags.items():
        cs = with_train(test, bases.get(tag, base))
        for prof in PROFILES:
            path = out / f"{tag}_{prof}.npz"
            read_chip(cs, prof, CHIP_SEED)[0].save(path)
            built[path.name] = CaseSet.load(path).sha256()
    summary = {"case_sets_sha256": built, "checks": checks, "seeds": {"case": CASE_SEED, "chip": CHIP_SEED},
               "programs": list(PROGRAMS), "inputs_sha256": dict(sorted(sha.items())),
               "wall_s": round(time.perf_counter() - t0, 1)}
    manifest.write_json(summary, str(out / "build.json"))
    print({k: summary[k] for k in ("case_sets_sha256", "checks", "wall_s")})


if __name__ == "__main__":
    main(sys.argv[1])
