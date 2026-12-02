"""Build G109 amendment Parts A (cva6 unseen-design, FF) and D7 (g71 swapped-stack) on g71_3d."""
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.g84 import make_cases as mc
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.estimate.placement import uniform_grid
from opentsense.power import maps as pmaps

CVA6_KERNELS = ("k0", "k1", "k2")
CVA6_SEED = 1091
G75_POWER_DIR = ROOT / "gates/g75/runs/main/power"
G75_RESULT = ROOT / "gates/g75/record/result.json"
CVA6_LOC = ROOT.parents[1] / "_build/g52/asap7-cva6/inst_loc.csv"
TT_CPU_DIR = ROOT / "gates/g81b/runs/g109-ibex-tt"
OUT_DIR = ROOT / "gates/g109/runs/amend"


def _write_json(obj, path):
    """Write UTF-8 LF JSON cleanly."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, allow_nan=False)
        fh.write("\n")


def _g71_common(hashed):
    """Factor g71_3d once and return shared stack, operator R, sensors, block geometry, and plumbing."""
    stack, dies, solve = mc.factor()
    hashed(str(ROOT / "configs/stacks/g71_3d.yaml"))
    hashed(str(ROOT / "gates/g71/runs/main/3d/operator/pact.A.npz"))
    Z = np.load(hashed(str(ROOT / "gates/g71/inputs/maps.npz")))
    act = Z["act3"]
    (r0, c0), (r1, c1) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
    bs, dark = int(r1 - r0), np.where(act, 0.0, 0.4 / (~act).sum())
    key = {"top": "tpu", "bot": "cpu"}
    T0 = solve([{d: Z[f"{key[d]}_s0"] for d in dies}])[0]
    F = np.load(hashed(str(ROOT / "gates/g71/runs/main/3d_fields.npz")))
    plumb = {d: float(np.abs(T0[i] - F[f"s0_{d}_pact"]).max()) for i, d in enumerate(dies)}
    nx, ny = stack.grid
    bins = mc.bin_slices(0, ny, 0, nx)
    basis = []
    for d in dies:
        for r, c in bins:
            M = np.zeros((ny, nx))
            M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])
    sites = [divmod(int(s), nx) for s in uniform_grid((ny, nx), mc.M_PER_DIE, offset=0.5)]
    sens = np.array([(i, r, c) for i in range(len(dies)) for r, c in sites], dtype=int)
    tz = np.load(hashed(str(ROOT / "gates/g100/record/tpu-800/maps.npz")))
    tpu = {w: mc.resample(tz[w], bs) for w in mc.TPU_WORKLOADS}
    tpu_rel = {w: float(tpu[w].sum() / tpu["W1"].sum()) for w in tpu}
    return {
        "stack": stack, "dies": dies, "solve": solve, "R": R, "sens": sens, "plumb": plumb,
        "box": (int(r0), int(r1), int(c0), int(c1), bs), "dark": dark, "tpu": tpu, "tpu_rel": tpu_rel,
    }


def load_cva6_maps(hashed):
    """Tile G75 FF cva6 k0-k2 power reports to 32x32 and verify totals against G75's record within 1e-3."""
    rec = json.loads(Path(hashed(str(G75_RESULT))).read_text(encoding="utf-8"))["cva6"]
    box, pos = pmaps.read_locations(hashed(str(CVA6_LOC)))
    out, totals, rel_err = {}, {}, {}
    for k in CVA6_KERNELS:
        p = hashed(str(G75_POWER_DIR / f"cva6_{k}.txt"))
        inst, _ = pmaps.read_power(p)
        m, _ = pmaps.tile_map(inst, box, pos, (32, 32))
        rec_w = float(rec["totals_W"][k])
        err = abs(float(m.sum()) - rec_w) / rec_w
        if err > 1e-3:
            raise ValueError(f"cva6 {k} tile sum {m.sum():.6f} differs from G75 record {rec_w:.6f} by {err:.4g}")
        out[k], totals[k], rel_err[k] = m, float(m.sum()), float(err)
    return out, totals, rel_err


def build_cva6(out_npz, ctx, cva6_maps, cva6_totals, cva6_rel, base_sha):
    """Build held-out cva6 unseen-design case set (FF corner, all test) on g71_3d."""
    stack, dies, solve, R, sens = ctx["stack"], ctx["dies"], ctx["solve"], ctx["R"], ctx["sens"]
    r0, r1, c0, c1, bs = ctx["box"]
    dark, tpu, tpu_rel = ctx["dark"], ctx["tpu"], ctx["tpu_rel"]
    nx, ny = stack.grid
    rng = np.random.default_rng(CVA6_SEED)
    mean_cva6 = float(np.mean([cva6_maps[k].sum() for k in CVA6_KERNELS]))
    cva_res = {k: mc.resample(cva6_maps[k], bs) for k in CVA6_KERNELS}

    powers, P_bins, groups, tpu_w = [], [], [], []
    for k in CVA6_KERNELS:
        for _ in range(mc.SEGS):
            cpu_w = mc.CPU_BLOCK_W * (cva6_maps[k].sum() / mean_cva6) * rng.uniform(0.9, 1.1)
            bot = dark.copy()
            bot[r0:r1, c0:c1] += cva_res[k] / cva_res[k].sum() * cpu_w
            w = mc.TPU_WORKLOADS[rng.integers(3)]
            top = dark.copy()
            top[r0:r1, c0:c1] += tpu[w] / tpu[w].sum() * mc.TPU_BLOCK_W * tpu_rel[w] * rng.uniform(0.9, 1.1)
            powers.append({"top": top, "bot": bot})
            P_bins.append([M.reshape(mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((1, 3)).ravel() for M in (top, bot)])
            groups.append(f"cva6_{k}")
            tpu_w.append(w)

    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0.0, mc.NOISE, (len(T), len(sens)))
    n = len(powers)
    cs = CaseSet({
        "T": T.astype(np.float32), "P": np.array(P_bins, np.float32), "R": R.astype(np.float32),
        "readings": readings, "sensors": sens, "noise_K": mc.NOISE,
        "split": np.full(n, "test"), "group": np.array(groups), "tag": np.full(n, "unseen-design"),
        "tpu_workload": np.array(tpu_w), "dies": np.array(dies),
        "buried": np.array([d != dies[0] for d in dies]), "cell_um": float(stack.size_um[0] / nx), "stack_id": stack.name,
    })
    out_npz = Path(out_npz)
    out_npz.parent.mkdir(parents=True, exist_ok=True)
    cs.save(out_npz)
    info = {
        "sha256": cs.sha256(), "cases": cs.N, "split": {"train": 0, "cal": 0, "test": cs.N},
        "tag": "unseen-design", "design": "cva6", "corner": "FF",
        "cva6_kernels": list(CVA6_KERNELS), "cva6_totals_W": cva6_totals, "cva6_tile_rel_vs_g75": cva6_rel,
        "inputs_sha256": dict(sorted(base_sha.items())), "plumbing_max_dT_K": ctx["plumb"],
        "seed": CVA6_SEED, "noise_K": mc.NOISE, "sensors_per_die": mc.M_PER_DIE, "bins_per_die": mc.NBIN * mc.NBIN,
        "peak_rise_K": {d: [float(T[:, i].max((1, 2)).min()), float(T[:, i].max((1, 2)).max())] for i, d in enumerate(dies)},
    }
    _write_json(info, out_npz.with_suffix(".json"))
    return info


def build_swapped(out_npz, ctx, spec, base_sha):
    """Build D7 swapped-stack set on g71_3d (Ibex on top, TPU on buried bot), check.py-compatible."""
    stack, dies, solve, R, sens = ctx["stack"], ctx["dies"], ctx["solve"], ctx["R"], ctx["sens"]
    r0, r1, c0, c1, bs = ctx["box"]
    dark, tpu, tpu_rel = ctx["dark"], ctx["tpu"], ctx["tpu_rel"]
    nx, ny = stack.grid
    inputs_sha = dict(base_sha)

    def hashed(path):
        inputs_sha[mc._rel(path)] = manifest.file_sha256(path)
        return path

    rng = np.random.default_rng(mc.SEED)
    with open(hashed(spec.cpu_result_path or os.path.join(spec.cpu_run_dir, "result.json")), encoding="utf-8") as fh:
        g81b = json.load(fh)["programs"]
    progs = sorted(p for p in g81b if p != "idle_pass1" and "dyn_W" in g81b[p])
    tl = {p: np.loadtxt(hashed(os.path.join(spec.cpu_run_dir, p, "timeline.csv")), delimiter=",")[:, 1:] for p in progs}
    split_of, norm_progs = mc.resolve_split_and_norm(progs, spec, rng)
    med = float(np.median([g81b[p]["dyn_W"]["mean"] for p in norm_progs]))
    if spec.split_pin_path:
        hashed(spec.split_pin_path)

    powers, P_bins, meta = [], [], []
    for p in progs:
        X = tl[p]
        segs = np.array_split(np.arange(len(X)), mc.SEGS)
        mean_tog = X.sum(1).mean()
        for s in segs:
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)
            cpu_block = mc.CPU_BLOCK_W * g81b[p]["dyn_W"]["mean"] / med * X[s].sum(1).mean() / mean_tog
            cpu = dark.copy()
            cpu[r0:r1, c0:c1] += np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * cpu_block
            w = mc.TPU_WORKLOADS[rng.integers(3)]
            t = dark.copy()
            t[r0:r1, c0:c1] += tpu[w] / tpu[w].sum() * mc.TPU_BLOCK_W * tpu_rel[w] * rng.uniform(0.9, 1.1)
            powers.append({"top": cpu, "bot": t})   # swapped: low-power Ibex on top, high-power TPU on buried bot
            P_bins.append([M.reshape(mc.NBIN, ny // mc.NBIN, mc.NBIN, nx // mc.NBIN).sum((1, 3)).ravel() for M in (cpu, t)])
            meta.append((p, w))

    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0.0, mc.NOISE, (len(T), len(sens)))
    group = np.array([m[0] for m in meta])
    split = np.array([split_of[g] for g in group])
    tag = np.where(split == "test", "unseen-workload", "seen-group")
    cs = CaseSet({
        "T": T.astype(np.float32), "P": np.array(P_bins, np.float32), "R": R.astype(np.float32),
        "readings": readings, "sensors": sens, "noise_K": mc.NOISE, "split": split, "group": group, "tag": tag,
        "tpu_workload": np.array([m[1] for m in meta]), "dies": np.array(dies),
        "buried": np.array([d != dies[0] for d in dies]), "cell_um": float(stack.size_um[0] / nx), "stack_id": stack.name,
    })
    out_npz = Path(out_npz)
    out_npz.parent.mkdir(parents=True, exist_ok=True)
    cs.save(out_npz)
    spec_record = {k: mc._rel(v) if k.endswith(("_dir", "_path")) and v else v for k, v in asdict(spec).items()}
    info = {
        "sha256": cs.sha256(), "cases": cs.N, "swapped_dies": True,
        "split": {s: int((split == s).sum()) for s in mc.SPLITS},
        "programs_by_split": {s: sorted(p for p, v in split_of.items() if v == s) for s in mc.SPLITS},
        "normalisation_programs": list(norm_progs), "normalisation_median_W": med,
        "spec": spec_record, "inputs_sha256": dict(sorted(inputs_sha.items())),
        "plumbing_max_dT_K": ctx["plumb"], "seed": mc.SEED, "noise_K": mc.NOISE,
        "sensors_per_die": mc.M_PER_DIE, "bins_per_die": mc.NBIN * mc.NBIN,
        "peak_rise_K": {d: [float(T[:, i].max((1, 2)).min()), float(T[:, i].max((1, 2)).max())] for i, d in enumerate(dies)},
    }
    _write_json(info, out_npz.with_suffix(".json"))
    return info


def main():
    """Build cva6.npz and g71_swapped.npz under gates/g109/runs/amend/ and check integrity bars."""
    t0 = time.perf_counter()
    shared_sha = {}

    def hashed(path):
        shared_sha[mc._rel(path)] = manifest.file_sha256(path)
        return path

    hashed(__file__)
    ctx = _g71_common(hashed)
    cva_sha = dict(shared_sha)

    def cva_hashed(path):
        cva_sha[mc._rel(path)] = manifest.file_sha256(path)
        return path

    cva_maps, cva_totals, cva_rel = load_cva6_maps(cva_hashed)
    cva_info = build_cva6(OUT_DIR / "cva6.npz", ctx, cva_maps, cva_totals, cva_rel, cva_sha)
    swap_info = build_swapped(OUT_DIR / "g71_swapped.npz", ctx, mc.spec_v2(str(TT_CPU_DIR), "g71"), shared_sha)

    from gates.g109 import check
    swap_bars = check.check(swap_info, CaseSet.load(OUT_DIR / "g71_swapped.npz"))
    if not all(swap_bars.values()):
        raise RuntimeError(f"g71_swapped failed check.py bars: {swap_bars}")
    cva_cs = CaseSet.load(OUT_DIR / "cva6.npz")
    cva_bars = {
        "1_g75_totals_within_1e3": max(cva_rel.values()) <= 1e-3,
        "2_all_test_unseen_design": bool((cva_cs.split == "test").all() and (cva_cs.tag == "unseen-design").all()),
        "3_corner_FF": cva_info["corner"] == "FF",
        "4_plumbing": max(cva_info["plumbing_max_dT_K"].values()) <= check.PLUMB_K,
    }
    if not all(cva_bars.values()):
        raise RuntimeError(f"cva6 failed integrity bars: {cva_bars}")

    wall_s = round(time.perf_counter() - t0, 2)
    peak_gb = round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e9, 3)
    print(f"cva6: sha={cva_info['sha256'][:12]} cases={cva_info['cases']} peak_K={cva_info['peak_rise_K']} bars={cva_bars}")
    print(f"g71_swapped: sha={swap_info['sha256'][:12]} cases={swap_info['cases']} peak_K={swap_info['peak_rise_K']} bars={swap_bars}")
    print(f"done in {wall_s} s, peak_rss_GB={peak_gb}")


if __name__ == "__main__":
    main()
