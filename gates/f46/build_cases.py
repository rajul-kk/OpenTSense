"""F46: the sealed test case sets, built on G109's frozen stacks with G109's own case recipe.

Tags (all split = test, one group per program, kernel or zone):
  g71_workload, s2_workload  `unseen-workload`: the 5 Embench programs captured by gates/f46/capture (run v1), through
                             G84's segment recipe (`make_cases.main`) with G109's normaliser (median dyn_W of G109's
                             train programs) and budget; 5 groups x 20 segments.
  g71_ihp                    `unseen-design-ihp`: G75's IHP sg13g2 Ibex kernels k0-k4 (typ), tiled as G109's cva6 tag
                             (`amend_cases.build_cva6`); budget x kernel total / mean of the active k0-k3 (k4 sleeps; G53/G75); 5 x 20.
  g71_cva6                   `unseen-design-cva6`: G75's CVA6 k3-k4 (FF), same recipe; budget x kernel total / mean of
                             the tiled k0-k2 (G109 cva6 tag scale); 2 x 20 (report only: fewer than 4 groups).
  g71_hotspot                `unseen-hotspot`: the registered generator (`hotspot_powers`, draft section 8 item 10).
Checks before anything is written: the per-program recipe reproduces G109's g71 and s2 case sets exactly (every
CaseSet key but the tag) from G109's inputs and seed, with PACT plumbing <= 0.01 K; the dynamic-power reader reproduces G109's result.json dyn_W on G109's run;
R and sensor sites equal G109's; every F46 power report has a Total line and >= 99% annotated pins; IHP and CVA6
tile sums are within 1e-3 of their reports' totals (and of G75's record for CVA6). Nothing is scored; the test
tags' temperatures are written to the .npz only, never printed or put in the metadata.
Usage (from opentsense/): python gates/f46/build_cases.py <out dir>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.g84 import make_cases as mc
from gates.g109 import amend_cases as am
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.estimate.placement import uniform_grid
from opentsense.power import maps as pmaps

SEEDS = {"workload": 89, "ihp": 4601, "cva6": 4602, "hotspot": 4603}
F46_RUN = ROOT / "gates/f46/capture/runs/v1"
F46_PROGRAMS = ("cubic", "minver", "nbody", "primecount", "st")
G109_RUN = ROOT / "gates/g81b/runs/g109-ibex-tt"
G109_CASES = {"g71": ROOT / "gates/g109/runs/gated/g71.npz", "s2": ROOT / "gates/g109/runs/gated/s2.npz"}
G75_POWER = ROOT / "gates/g75/runs/main/power"
G75_RECORD = ROOT / "gates/g75/record/result.json"
IHP_LOC = ROOT.parents[1] / "_build/g53/ihp-sg13g2-ibex/inst_loc.csv"
IHP_KERNELS, CVA6_KERNELS, CVA6_G109_KERNELS = ("k0", "k1", "k2", "k3", "k4"), ("k3", "k4"), ("k0", "k1", "k2")
IHP_ACTIVE = ("k0", "k1", "k2", "k3")             # k4 is the sleep kernel; G53/G75 define IHP's mean over k0-k3
MIN_ANN, TILE_TOL, PLUMB_K = 0.99, 1e-3, 0.01
# unseen-hotspot generator (draft section 8 item 10): 8 sub-zones of 5 x 10 cells tile the 20 x 20 CPU block
ZONES = [(zr, zc) for zr in range(4) for zc in range(2)]
ZONE_H, ZONE_W, HOT_CASES, HOT_SHARE = 5, 10, 20, 0.75
BOT_SIDE, TOP_SIDE = (4, 8), (6, 12)


def dyn_mean(run, p, hashed=str):
    """Mean over p's windows of dynamic power (internal + switching, OpenSTA's Total line), as G81b's evaluate.py.
    `hashed` records each file read (the windows list and every report)."""
    starts = Path(hashed(str(run / "windows" / f"{p}.txt"))).read_text().split()
    if not starts:
        raise ValueError(f"{p}: no windows")
    vals = []
    for i in range(len(starts)):
        f = Path(hashed(str(run / p / "power" / f"w{i:03d}.txt")))
        text = f.read_text(errors="replace")
        line = [x for x in text.splitlines() if x.startswith("Total")]
        ann = pmaps.read_annotation(f)
        if len(line) != 1 or not ann or ann[0] / (ann[0] + ann[1]) < MIN_ANN:
            raise ValueError(f"{f}: no single Total line or annotation below {MIN_ANN}")
        internal, switching = (float(v) for v in line[0].split()[1:3])
        vals.append(internal + switching)
    return float(np.mean(vals))


def timeline(run, p, hashed):
    return np.loadtxt(hashed(str(run / p / "timeline.csv")), delimiter=",")[:, 1:]


def g71_context(hashed):
    ctx = am._g71_common(hashed)
    ctx.update(stack_name="g71", cpu_budget=mc.CPU_BLOCK_W, crop=None)
    return ctx


def s2_context(hashed):
    """S2 as make_cases.main builds it: G93 stack, captured operator, bins and sensors on powered silicon only."""
    stack, dies, solve, P_nom, (i0, i1, j0, j1), ref = mc.factor_s("s2", str(ROOT / "gates/g109/runs/op-s2"), hashed)
    T0 = solve([P_nom])[0]
    plumb = {d: float(np.abs(T0[i] - ref[d]).max()) for i, d in enumerate(dies)}
    nx, ny = stack.grid
    dy, dx, bins = i1 - i0, j1 - j0, mc.bin_slices(i0, i1, j0, j1)
    basis = []
    for d in dies:
        for r, c in bins:
            M = np.zeros((ny, nx))
            M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])[..., i0:i1, j0:j1]
    sites = [divmod(int(s), dx) for s in uniform_grid((dy, dx), mc.M_PER_DIE, offset=0.5)]
    sens = np.array([(i, i0 + r, j0 + c) for i in range(len(dies)) for r, c in sites])
    tier_w = {d: float(P_nom[d].sum()) for d in dies}
    return {"stack": stack, "dies": dies, "solve": solve, "R": R, "sens": sens, "plumb": plumb, "bins": bins,
            "P_nom": P_nom, "box": (i0, i1, j0, j1), "stack_name": "s2", "cpu_budget": tier_w["base"],
            "crop": (i0, i1, j0, j1)}


def workload_powers(ctx, progs, dyn, tl, med, rng):
    """G84's per-segment power maps (`make_cases.main`, g71 and s2 branches) for `progs`, drawing from `rng`."""
    dies, (ny, nx) = ctx["dies"], ctx["stack"].grid[::-1]
    powers, P_bins, meta = [], [], []
    for p in progs:
        X = tl[p]
        mean_tog = X.sum(1).mean()
        for s in np.array_split(np.arange(len(X)), mc.SEGS):
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)
            cpu_block = ctx["cpu_budget"] * dyn[p] / med * X[s].sum(1).mean() / mean_tog
            if ctx["stack_name"] == "g71":
                r0, r1, c0, c1, bs = ctx["box"]
                cpu = ctx["dark"].copy()
                cpu[r0:r1, c0:c1] += np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * cpu_block
                w = mc.TPU_WORKLOADS[rng.integers(3)]
                t = tpu_map(ctx, w, rng)
                powers.append({"top": t, "bot": cpu})
                P_bins.append([M.reshape(mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((1, 3)).ravel() for M in (t, cpu)])
            else:
                i0, i1, j0, j1 = ctx["box"]
                base = np.zeros((ny, nx))
                base[i0:i1, j0:j1] = mc.resample(share, i1 - i0, j1 - j0) * cpu_block
                pm = {d: ctx["P_nom"][d] * rng.uniform(0.85, 1.15) for d in dies if d != "base"} | {"base": base}
                powers.append(pm)
                w = "dram"
                P_bins.append([[pm[d][r, c].sum() for r, c in ctx["bins"]] for d in dies])
            meta.append((p, w))
    return powers, P_bins, meta


def tpu_map(ctx, w, rng):
    """G84's top-die TPU map for workload w with its seeded +-10% factor (g71)."""
    r0, r1, c0, c1, _ = ctx["box"]
    t = ctx["dark"].copy()
    t[r0:r1, c0:c1] += ctx["tpu"][w] / ctx["tpu"][w].sum() * mc.TPU_BLOCK_W * ctx["tpu_rel"][w] * rng.uniform(0.9, 1.1)
    return t


def case_set(ctx, powers, P_bins, meta, rng, split, tag):
    """Solve, add G84's sensor noise from `rng`, crop to powered silicon on S stacks, and pack a CaseSet."""
    solve, sens, dies, stack = ctx["solve"], ctx["sens"], ctx["dies"], ctx["stack"]
    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0, mc.NOISE, (len(T), len(sens)))
    if ctx["crop"]:
        i0, i1, j0, j1 = ctx["crop"]
        T, sens = T[..., i0:i1, j0:j1], sens - np.array([0, i0, j0])
    n = len(meta)
    split = np.array(split) if not isinstance(split, str) else np.full(n, split)
    tag = np.array(tag) if not isinstance(tag, str) else np.full(n, tag)
    return CaseSet({"T": T.astype(np.float32), "P": np.array(P_bins, np.float32), "R": ctx["R"].astype(np.float32),
                    "readings": readings, "sensors": sens, "noise_K": mc.NOISE, "split": split,
                    "group": np.array([m[0] for m in meta]), "tag": tag, "tpu_workload": np.array([m[1] for m in meta]),
                    "dies": np.array(dies), "buried": np.array([d != dies[0] for d in dies]),
                    "cell_um": float(stack.size_um[0] / stack.grid[0]), "stack_id": stack.name})


def g109_inputs(hashed):
    """G109's programs, dyn_W, timelines, split and normaliser, as make_cases.main reads them (spec v2)."""
    res = json.loads(Path(hashed(str(G109_RUN / "result.json"))).read_text(encoding="utf-8"))["programs"]
    progs = sorted(p for p in res if p != "idle_pass1" and "dyn_W" in res[p])
    spec = mc.spec_v2(str(G109_RUN), "g71")
    split_of, norm = mc.resolve_split_and_norm(progs, spec, None)
    dyn = {p: res[p]["dyn_W"]["mean"] for p in progs}
    tl = {p: timeline(G109_RUN, p, hashed) for p in progs}
    return progs, dyn, tl, split_of, float(np.median([dyn[p] for p in norm]))


def check_reproduces_g109(ctx, g109):
    """The recipe here, fed G109's inputs and seed, gives G109's case set array for array (exits otherwise)."""
    progs, dyn, tl, split_of, med = g109
    rng = np.random.default_rng(mc.SEED)
    powers, P_bins, meta = workload_powers(ctx, progs, dyn, tl, med, rng)
    split = [split_of[m[0]] for m in meta]
    cs = case_set(ctx, powers, P_bins, meta, rng, split, "x")
    ref = CaseSet.load(G109_CASES[ctx["stack_name"]])
    if set(cs.a) != set(ref.a):
        sys.exit(f"{ctx['stack_name']}: CaseSet keys differ from G109's")
    for k in sorted(set(ref.a) - {"tag"}):
        a, b = cs.a[k], ref.a[k]
        if a.shape != b.shape or not np.array_equal(a, b):
            sys.exit(f"{ctx['stack_name']}: {k} differs from G109's case set: the recipe is not G109's")
    return True


def check_dyn_reader(hashed):
    """dyn_mean on G109's run equals G109's recorded dyn_W for every program (exits otherwise)."""
    res = json.loads(Path(hashed(str(G109_RUN / "result.json"))).read_text(encoding="utf-8"))["programs"]
    for p in sorted(p for p in res if p != "idle_pass1" and "dyn_W" in res[p]):
        if not np.isclose(dyn_mean(G109_RUN, p), res[p]["dyn_W"]["mean"], rtol=1e-12, atol=0):
            sys.exit(f"dyn_mean({p}) differs from G109's result.json")
    return True


def design_maps(prefix, kernels, loc, hashed):
    """{kernel: 32 x 32 tile map} from G75's power reports, each within TILE_TOL of its report's total."""
    box, pos = pmaps.read_locations(hashed(str(loc)))
    out = {}
    for k in kernels:
        inst, total = pmaps.read_power(hashed(str(G75_POWER / f"{prefix}_{k}.txt")))
        if not total:
            sys.exit(f"{prefix} {k}: report has no total")
        m, _ = pmaps.tile_map(inst, box, pos, (32, 32))
        if not abs(m.sum() - total) / total <= TILE_TOL:
            sys.exit(f"{prefix} {k}: tile sum {m.sum()} vs report total {total}")
        out[k] = m
    return out


def design_powers(ctx, prefix, maps, mean_w, rng):
    """G109's cva6 recipe (`amend_cases.build_cva6`): kernel map on the CPU block at budget x total / mean_w x U(0.9, 1.1)."""
    r0, r1, c0, c1, bs = ctx["box"]
    nx, ny = ctx["stack"].grid
    powers, P_bins, meta = [], [], []
    for k, m in maps.items():
        res = mc.resample(m, bs)
        for _ in range(mc.SEGS):
            bot = ctx["dark"].copy()
            bot[r0:r1, c0:c1] += res / res.sum() * mc.CPU_BLOCK_W * (m.sum() / mean_w) * rng.uniform(0.9, 1.1)
            w = mc.TPU_WORKLOADS[rng.integers(3)]
            top = tpu_map(ctx, w, rng)
            powers.append({"top": top, "bot": bot})
            P_bins.append([M.reshape(mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((1, 3)).ravel() for M in (top, bot)])
            meta.append((f"{prefix}_{k}", w))
    return powers, P_bins, meta


def rect(rng, side, centre, block):
    """A rectangle of seeded integer height and width in [side[0], side[1]] centred at `centre` (row, col), shifted
    to lie inside block = (r0, r1, c0, c1). Returns (row slice, col slice)."""
    r0, r1, c0, c1 = block
    h, w = (int(v) for v in rng.integers(side[0], side[1] + 1, size=2))
    top = int(np.clip(round(centre[0] - h / 2), r0, r1 - h))
    left = int(np.clip(round(centre[1] - w / 2), c0, c1 - w))
    return slice(top, top + h), slice(left, left + w)


def concentrated(ctx, rs, cs, watts):
    """dark + HOT_SHARE of `watts` uniform on the rectangle and the rest uniform on the rest of the block."""
    r0, r1, c0, c1, _ = ctx["box"]
    hot = np.zeros(ctx["dark"].shape, bool)
    hot[rs, cs] = True
    rest = np.zeros_like(hot)
    rest[r0:r1, c0:c1] = True
    rest &= ~hot
    m = ctx["dark"].copy()
    m[hot] += HOT_SHARE * watts / hot.sum()
    m[rest] += (1 - HOT_SHARE) * watts / rest.sum()
    return m


def hotspot_powers(ctx, rng):
    """unseen-hotspot: per zone z (group hot_z<z>), HOT_CASES cases. Bottom die: a rectangle of side in BOT_SIDE
    centred on the zone, holding 75% of CPU_BLOCK_W x U(0.9, 1.1), the rest spread over the block. Top die: a TPU
    workload drawn as G84 does, with power TPU_BLOCK_W x its total relative to W1 x U(0.9, 1.1), 75% on a rectangle
    of side in TOP_SIDE centred on a uniformly drawn block cell, the rest spread over the block."""
    r0, r1, c0, c1, _ = ctx["box"]
    block = (r0, r1, c0, c1)
    nx, ny = ctx["stack"].grid
    powers, P_bins, meta = [], [], []
    for z, (zr, zc) in enumerate(ZONES):
        centre = (r0 + zr * ZONE_H + ZONE_H / 2, c0 + zc * ZONE_W + ZONE_W / 2)
        for _ in range(HOT_CASES):
            bot = concentrated(ctx, *rect(rng, BOT_SIDE, centre, block), mc.CPU_BLOCK_W * rng.uniform(0.9, 1.1))
            w = mc.TPU_WORKLOADS[rng.integers(3)]
            watts = mc.TPU_BLOCK_W * ctx["tpu_rel"][w] * rng.uniform(0.9, 1.1)
            top_centre = (r0 + rng.integers(0, r1 - r0) + 0.5, c0 + rng.integers(0, c1 - c0) + 0.5)
            top = concentrated(ctx, *rect(rng, TOP_SIDE, top_centre, block), watts)
            powers.append({"top": top, "bot": bot})
            P_bins.append([M.reshape(mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((1, 3)).ravel() for M in (top, bot)])
            meta.append((f"hot_z{z}", w))
    return powers, P_bins, meta


def write(cs, out, info):
    out.parent.mkdir(parents=True, exist_ok=True)
    cs.save(out)
    info = {"sha256": cs.sha256(), "cases": cs.N, "groups": sorted(set(cs.group.tolist())),
            "tag": str(cs.tag[0]), "split": {"test": cs.N}, **info}
    am._write_json(info, out.with_suffix(".json"))
    return info["sha256"]


def main(out_dir):
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    sha = {}

    def hashed(path):
        sha[mc._rel(path)] = manifest.file_sha256(path)
        return path

    hashed(__file__)
    checks = {"dyn_reader_reproduces_g109": check_dyn_reader(hashed)}
    g109 = g109_inputs(hashed)
    med = g109[4]
    dyn = {p: dyn_mean(F46_RUN, p, hashed) for p in F46_PROGRAMS}
    tl = {p: timeline(F46_RUN, p, hashed) for p in F46_PROGRAMS}
    contexts = {"g71": g71_context(hashed), "s2": s2_context(hashed)}
    built = {}
    for name, ctx in contexts.items():
        checks[f"{name}_recipe_reproduces_g109"] = check_reproduces_g109(ctx, g109)
        checks[f"{name}_plumbing_K"] = ctx["plumb"]
        plumb = ctx["plumb"].values() if isinstance(ctx["plumb"], dict) else [ctx["plumb"]]
        if not max(plumb) <= PLUMB_K:
            sys.exit(f"{name}: plumbing parity {ctx['plumb']} K above {PLUMB_K} K")
        rng = np.random.default_rng(SEEDS["workload"])
        powers, P_bins, meta = workload_powers(ctx, F46_PROGRAMS, dyn, tl, med, rng)
        cs = case_set(ctx, powers, P_bins, meta, rng, "test", "unseen-workload")
        built[f"{name}_workload"] = write(cs, out_dir / f"{name}_workload.npz",
                                          {"seed": SEEDS["workload"], "normalisation_median_W": med,
                                           "stack": name, "programs": list(F46_PROGRAMS)})
    g71 = contexts["g71"]
    rec = json.loads(Path(hashed(str(G75_RECORD))).read_text(encoding="utf-8"))["cva6"]["totals_W"]
    ihp = design_maps("ihp", IHP_KERNELS, IHP_LOC, hashed)
    cva = design_maps("cva6", CVA6_G109_KERNELS + CVA6_KERNELS, am.CVA6_LOC, hashed)
    for k, m in cva.items():
        if not abs(m.sum() - rec[k]) / rec[k] <= TILE_TOL:
            sys.exit(f"cva6 {k}: tile sum {m.sum()} vs G75 record {rec[k]}")
    designs = {"ihp": (ihp, float(np.mean([ihp[k].sum() for k in IHP_ACTIVE])), "unseen-design-ihp"),
               "cva6": ({k: cva[k] for k in CVA6_KERNELS}, float(np.mean([cva[k].sum() for k in CVA6_G109_KERNELS])),
                        "unseen-design-cva6")}
    for name, (maps, mean_w, tag) in designs.items():
        rng = np.random.default_rng(SEEDS[name])
        powers, P_bins, meta = design_powers(g71, name, maps, mean_w, rng)
        cs = case_set(g71, powers, P_bins, meta, rng, "test", tag)
        built[f"g71_{name}"] = write(cs, out_dir / f"g71_{name}.npz", {"seed": SEEDS[name], "normaliser_W": mean_w})
    rng = np.random.default_rng(SEEDS["hotspot"])
    powers, P_bins, meta = hotspot_powers(g71, rng)
    cs = case_set(g71, powers, P_bins, meta, rng, "test", "unseen-hotspot")
    built["g71_hotspot"] = write(cs, out_dir / "g71_hotspot.npz", {"seed": SEEDS["hotspot"]})
    summary = {"case_sets_sha256": built, "checks": checks, "inputs_sha256": dict(sorted(sha.items())),
               "wall_s": round(time.perf_counter() - t0, 1),
               "peak_rss_GB": round(psutil.Process().memory_info().peak_wset / 2**30, 3)}
    am._write_json(summary, out_dir / "build.json")
    print(json.dumps({k: summary[k] for k in ("case_sets_sha256", "checks", "wall_s", "peak_rss_GB")}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
