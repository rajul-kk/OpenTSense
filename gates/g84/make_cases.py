"""G84 case set: the G71 3D stack (TPU die on top, CPU die buried) driven by G81b whole-program activity.

Physics: the steady rise is G^-1 P with G = PACT's own conductance matrix, captured in G71 (`../g71/runs/main/3d/
operator/pact.A.npz`; G71 checked the operator against full solves). The matrix is factorised once here.
Plumbing check first: G71's seed-0 power solved with this factorisation must equal G71's stored PACT fields.

Power (G38/G71 layout: 1 mm active block at (1, 1) mm on each 3 x 3 mm die, 0.05 W/mm^2 dark power elsewhere):
- CPU die (buried): each G81b program's toggle timeline (4 x 4 regions per 1,000 cycles) is cut into SEGS segments;
  a segment's region shares are spread over the active block, and its block power is 1.07 W (G71's CPU block) x the
  program's mean dynamic power / the suite median x the segment's toggles / the program's mean toggles.
- TPU die (top): G72's TPU maps W1, W2, W3 resampled onto the block, scaled to 6.94 W (G71's TPU block) x their total
  relative to W1, times a seeded uniform factor in [0.9, 1.1]; the workload is drawn per case (seeded).
Sensors: 8 per die on a uniform grid of each die's source layer; readings = true rise + N(0, NOISE^2).
Splits by program (the protocol's grouping unit): seeded, 12 train, 4 cal, 4 test; idle is always in train.
Estimator knowledge: R, the response of each of 10 x 10 power bins per die (uniform power over a bin).

Usage:
  python gates/g84/make_cases.py <out.npz>
  python gates/g84/make_cases.py --v2 <out.npz> [--cpu-run <dir>] [--stack g71|s2|s4]
"""
import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.estimate.placement import uniform_grid
from opentsense.stack import model, to_pact
from opentsense.thermal import response
from opentsense.thermal.run import SUPERLU

SEED, SEGS, NOISE, M_PER_DIE, NBIN = 84, 20, 0.1, 8, 10
G71 = os.path.join(ROOT, "gates", "g71")
CPU_BLOCK_W, TPU_BLOCK_W = 1.0719, 6.9360          # G71 seed-0 block powers (cpu_s0 - 0.4 W dark, tpu_s0 - 0.4 W dark)
G84_SPLIT = os.path.join(ROOT, "gates/g84/dry/cases.json")
G84_SPLIT_SHA = "7cfeaae460fca0b0db4cf061c1328f41e0cb0889d8428bea2515212fbea34add"
TPU_WORKLOADS = ("W1", "W2", "W3")
SPLITS = ("train", "cal", "test")
STACKS = ("g71", "s2", "s4")


@dataclass(frozen=True)
class CaseSpec:
    """One case-set version's inputs. No split pin: G84's seeded split, normalised over all programs (v1)."""
    name: str
    cpu_run_dir: str
    tpu_maps_path: str
    tpu_keys: tuple
    split_pin_path: str | None = None
    cpu_result_path: str | None = None
    stack: str = "g71"
    op_dir: str | None = None
    cpu_scale: float = 1.0                      # absolute CPU block budget factor (F50's budget-scaled arms)
    dram_dir: str | None = None                 # S2 only: F49's per-bank DRAM energies (<prog>.npz + .json); None = seeded maps


def spec_v1():
    return CaseSpec("v1", os.path.join(ROOT, "gates/g81b/runs/main"), os.path.join(ROOT, "gates/g72/runs/main/maps.npz"),
                    ("tpu_W1", "tpu_W2", "tpu_W3"), cpu_result_path=os.path.join(ROOT, "gates/g81b/record/result.json"))


def spec_v2(cpu_run_dir=None, stack="g71"):
    op_dir = None if stack == "g71" else os.path.join(ROOT, "gates/g109/runs", f"op-{stack}")
    return CaseSpec("v2", cpu_run_dir or os.path.join(ROOT, "gates/g81b/runs/main"),
                    os.path.join(ROOT, "gates/g100/record/tpu-800/maps.npz"), TPU_WORKLOADS,
                    split_pin_path=G84_SPLIT, stack=stack, op_dir=op_dir)


def resolve_split_and_norm(progs, spec, rng):
    """(program -> split, normalisation programs). A pinned split always normalises on train only (L23, G109 bar 2)."""
    if spec.split_pin_path is None:
        order = rng.permutation([p for p in progs if p != "idle"])
        split_of = {p: "train" for p in order[:11]} | {p: "cal" for p in order[11:15]} | {p: "test" for p in order[15:19]} | {"idle": "train"}
        return split_of, list(progs)
    if manifest.file_sha256(spec.split_pin_path) != G84_SPLIT_SHA:
        raise ValueError(f"{spec.split_pin_path} is not G84's pinned split")
    with open(spec.split_pin_path, encoding="utf-8") as fh:
        pinned = json.load(fh)["programs_by_split"]
    split_of = {p: s for s in SPLITS for p in pinned[s]}
    if sorted(split_of) != sorted(progs) or sum(len(pinned[s]) for s in SPLITS) != len(progs):
        raise ValueError("the pinned split must hold every program exactly once")
    return split_of, sorted(p for p in progs if split_of[p] == "train")


def _rel(path):
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.abspath(path).replace(os.sep, "/")


def _make_solver(stack, A, src):
    nx, ny = stack.grid
    lu = sla.splu(A.tocsc(), **SUPERLU)
    dies = [d.name for d in stack.dies]

    def solve(powers):
        """powers: list of {die: (ny, nx) W} -> (n, D, ny, nx) rise."""
        B = np.zeros((A.shape[0], len(powers)))
        for j, p in enumerate(powers):
            r = response.rhs(stack, p, src); B[:len(r), j] = r
        X = lu.solve(B)
        out = np.zeros((len(powers), len(dies), ny, nx))
        for i, d in enumerate(dies):
            out[:, i] = X[src[d] * nx * ny:(src[d] + 1) * nx * ny].T.reshape(-1, ny, nx)[:, ::-1]
        return out
    return stack, dies, solve


def factor():
    stack = model.load(os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml"))
    nx, ny = stack.grid
    with tempfile.TemporaryDirectory() as td:
        _, src = to_pact.write(stack, {d.name: np.zeros((ny, nx)) for d in stack.dies}, td)
    return _make_solver(stack, sp.load_npz(os.path.join(G71, "runs/main/3d/operator/pact.A.npz")), src)


def factor_s(name, op_dir, hashed):
    """Load a G93 stack (500 um, 358.15 K) and its captured PACT operator (`gates/g109/capture_op.py`)."""
    from gates.g93 import stacks
    hashed(os.path.join(ROOT, "gates/g93/stacks.py"))
    with open(hashed(os.path.join(op_dir, "meta.json")), encoding="utf-8") as fh:
        meta = json.load(fh)
    st, P_nom = stacks.build(name, meta["cell_um"])
    j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
    # shortcut: expects capture_op.py layout (pact.A.npz + meta.json + ref.npz); upgrade if another format lands.
    stack, dies, solve = _make_solver(st, sp.load_npz(hashed(os.path.join(op_dir, "pact.A.npz"))), meta["src"])
    ref = np.load(hashed(os.path.join(op_dir, "ref.npz")))
    return stack, dies, solve, P_nom, (i0, i1, j0, j1), ref


def resample(M, ny, nx=None):
    """Area-weighted resample of (ky, kx) map M to (ny, nx), keeping its total."""
    nx = ny if nx is None else nx
    ky, kx = M.shape
    return (np.kron(M, np.ones((ny, nx))) / (ny * nx)).reshape(ny, ky, nx, kx).sum((1, 3))


def dram_maps(dram_dir, progs, rows, norm_progs, dies, full_shape, box, hashed):
    """F49: {program: [per segment {die: (ny, nx) W map}]} from per-window, per-bank DRAM energies.

    Each die's segment energy (8 banks + IO, summed over the segment's windows, which align with the timeline rows)
    goes onto `power.dram.layout`'s (1, 4) layout (8 banks, as LPDDR4; the seeded maps use 16) and IO strip, as W
    over the segment's duration, on the die footprint box = (i0, i1, j0, j1) of the full grid (the seeded maps sit
    there too; the margin around it is air). One factor for all
    dies and programs puts the median over `norm_progs` of a program's mean die power at the seeded maps' budget
    (stacks.S2_DRAM_W): same watts as the seeded maps, real shape and variation. Programs without a file are absent
    (they keep the seeded maps; F49's dry gives test programs no energies)."""
    from gates.g93 import stacks as g93
    from opentsense.power import dram
    i0, i1, j0, j1 = box

    def placed(m):
        full = np.zeros(full_shape)
        full[i0:i1, j0:j1] = m
        return full

    raw = {}
    for p in progs:
        f = os.path.join(dram_dir, f"{p}.npz")
        if not os.path.exists(f):
            continue
        z = np.load(hashed(f))
        with open(hashed(os.path.join(dram_dir, f"{p}.json")), encoding="utf-8") as fh:
            info = json.load(fh)
        if info["windows"] != rows[p]:
            raise ValueError(f"{p}: {info['windows']} DRAM windows vs {rows[p]} timeline rows")
        segs = np.array_split(np.arange(rows[p]), SEGS)
        raw[p] = [{d: placed(dram.window_maps((i1 - i0, j1 - j0), z[f"d{k}_bank_J"][s].sum(0)[None],
                                              z[f"d{k}_io_J"][s].sum(), len(s) * info["window_s"], banks=(1, 4))[0])
                   for k, d in enumerate(dies)} for s in segs]
    missing = [p for p in norm_progs if p not in raw]
    if missing:
        raise ValueError(f"normalisation programs without DRAM energies: {missing}")
    med = np.median([np.mean([sum(m.sum() for m in seg.values()) / len(dies) for seg in raw[p]]) for p in norm_progs])
    k = g93.S2_DRAM_W / med
    return {p: [{d: m * k for d, m in seg.items()} for seg in segs] for p, segs in raw.items()}


def bin_slices(i0, i1, j0, j1, nbin=NBIN):
    """nbin x nbin (row_slice, col_slice) partitioning powered silicon [i0:i1, j0:j1] via np.array_split."""
    rs = [slice(int(a[0]), int(a[-1]) + 1) for a in np.array_split(np.arange(i0, i1), nbin)]
    cs = [slice(int(a[0]), int(a[-1]) + 1) for a in np.array_split(np.arange(j0, j1), nbin)]
    return [(r, c) for r in rs for c in cs]


def main(out, spec=None):
    spec = spec or spec_v1()
    rng = np.random.default_rng(SEED)
    inputs_sha = {}

    def hashed(path):
        inputs_sha[_rel(path)] = manifest.file_sha256(path)
        return path

    is_g71 = spec.stack == "g71"
    if is_g71:
        stack, dies, solve = factor()
        hashed(os.path.join(ROOT, "configs/stacks/g71_3d.yaml")); hashed(os.path.join(G71, "runs/main/3d/operator/pact.A.npz"))
        Z = np.load(hashed(os.path.join(G71, "inputs", "maps.npz")))
        act = Z["act3"]
        (r0, c0), (r1, c1) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
        bs, dark = r1 - r0, np.where(act, 0.0, 0.4 / (~act).sum())
        key = {"top": "tpu", "bot": "cpu"}
        T0 = solve([{d: Z[f"{key[d]}_s0"] for d in dies}])[0]
        F = np.load(hashed(os.path.join(G71, "runs/main/3d_fields.npz")))
        plumb = {d: float(np.abs(T0[i] - F[f"s0_{d}_pact"]).max()) for i, d in enumerate(dies)}
        i0, i1, j0, j1 = 0, stack.grid[1], 0, stack.grid[0]
    else:
        stack, dies, solve, P_nom, (i0, i1, j0, j1), ref = factor_s(spec.stack, spec.op_dir, hashed)
        T0 = solve([P_nom])[0]
        plumb = {d: float(np.abs(T0[i] - ref[d]).max()) for i, d in enumerate(dies)}
    nx, ny = stack.grid
    dy, dx, bins = i1 - i0, j1 - j0, bin_slices(i0, i1, j0, j1)
    print("plumbing vs PACT (max |dT| K):", plumb, flush=True)

    # CPU segments from spec.cpu_run_dir (G81b format: result.json + <prog>/timeline.csv)
    with open(hashed(spec.cpu_result_path or os.path.join(spec.cpu_run_dir, "result.json")), encoding="utf-8") as fh:
        g81b = json.load(fh)["programs"]
    progs = sorted(p for p in g81b if p != "idle_pass1" and "dyn_W" in g81b[p])

    tl = {p: np.loadtxt(hashed(os.path.join(spec.cpu_run_dir, p, "timeline.csv")), delimiter=",")[:, 1:] for p in progs}
    if spec.stack != "s2":
        tz = np.load(hashed(spec.tpu_maps_path))
        tpu = {w: resample(tz[k], bs if is_g71 else dy, bs if is_g71 else dx)
               for w, k in zip(TPU_WORKLOADS, spec.tpu_keys, strict=True)}
        tpu_rel = {w: tpu[w].sum() / tpu["W1"].sum() for w in tpu}

    split_of, norm_progs = resolve_split_and_norm(progs, spec, rng)
    med = np.median([g81b[p]["dyn_W"]["mean"] for p in norm_progs])
    if spec.split_pin_path:
        hashed(spec.split_pin_path)
    hashed(__file__)

    powers, P_bins, meta = [], [], []
    tier_w = None if is_g71 else {d: float(P_nom[d].sum()) for d in dies}
    dmaps = {}
    if spec.dram_dir:
        if spec.stack != "s2":
            raise ValueError("dram_dir applies to the S2 stack only")
        core = [d for d in dies if d != "base"]
        dmaps = dram_maps(spec.dram_dir, progs, {p: len(tl[p]) for p in progs}, norm_progs, core, (ny, nx), (i0, i1, j0, j1), hashed)
    cpu_budget = (CPU_BLOCK_W if is_g71 else tier_w["base" if spec.stack == "s2" else "mid"]) * spec.cpu_scale
    for p in progs:
        X = tl[p]
        segs = np.array_split(np.arange(len(X)), SEGS)
        mean_tog = X.sum(1).mean()
        for si, s in enumerate(segs):
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)   # idle asleep: no toggles, 0 W
            cpu_block = cpu_budget * g81b[p]["dyn_W"]["mean"] / med * X[s].sum(1).mean() / mean_tog
            if is_g71:
                cpu = dark.copy(); cpu[r0:r1, c0:c1] += np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * cpu_block
                w = TPU_WORKLOADS[rng.integers(3)]
                t = dark.copy(); t[r0:r1, c0:c1] += tpu[w] / tpu[w].sum() * TPU_BLOCK_W * tpu_rel[w] * rng.uniform(0.9, 1.1)
                powers.append({"top": t, "bot": cpu})
                P_bins.append([M.reshape(NBIN, ny // NBIN, NBIN, nx // NBIN).sum((1, 3)).ravel() for M in (t, cpu)])
            elif spec.stack == "s2":
                base = np.zeros((ny, nx)); base[i0:i1, j0:j1] = resample(share, dy, dx) * cpu_block
                pm = {d: P_nom[d] * rng.uniform(0.85, 1.15) for d in dies if d != "base"} | {"base": base}
                if p in dmaps:   # the seeded draws above still run, so the sensor noise stream is unchanged
                    pm = dmaps[p][si] | {"base": base}
                powers.append(pm); w = "dram"
                P_bins.append([[pm[d][r, c].sum() for r, c in bins] for d in dies])
            else:
                wt, wb = TPU_WORKLOADS[rng.integers(3)], TPU_WORKLOADS[rng.integers(3)]
                pm = {d: np.zeros((ny, nx)) for d in dies}
                pm["top"][i0:i1, j0:j1] = tpu[wt] / tpu[wt].sum() * tier_w["top"] * tpu_rel[wt] * rng.uniform(0.9, 1.1)
                pm["mid"][i0:i1, j0:j1] = resample(share, dy, dx) * cpu_block
                pm["bot"][i0:i1, j0:j1] = tpu[wb] / tpu[wb].sum() * tier_w["bot"] * tpu_rel[wb] * rng.uniform(0.9, 1.1)
                powers.append(pm); w = f"{wt}/{wb}"
                P_bins.append([[pm[d][r, c].sum() for r, c in bins] for d in dies])
            meta.append((p, w))
    print(f"{len(powers)} cases from {len(progs)} programs; solving", flush=True)
    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])

    # bin operator: uniform power over each bin of each die (powered silicon only on S stacks)
    basis = []
    for d in dies:
        for r, c in bins:
            M = np.zeros((ny, nx)); M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])

    sites = [divmod(int(s), dx) for s in uniform_grid((dy, dx), M_PER_DIE, offset=0.5)]
    sens = np.array([(i, i0 + r, j0 + c) for i in range(len(dies)) for r, c in sites])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0, NOISE, (len(T), len(sens)))
    if not is_g71:   # S stacks: keep powered silicon only, so field metrics are not diluted by air/mould cells
        T, R = T[..., i0:i1, j0:j1], R[..., i0:i1, j0:j1]
        sens = sens - np.array([0, i0, j0])
    group = np.array([m[0] for m in meta])
    if spec.stack == "s4":
        split, tag = np.full(len(meta), "test"), np.full(len(meta), "unseen-stack")
    else:
        split = np.array([split_of[g] for g in group])
        tag = np.where(split == "test", "unseen-workload", "seen-group")
    cs = CaseSet({"T": T.astype(np.float32), "P": np.array(P_bins, np.float32), "R": R.astype(np.float32), "readings": readings,
                  "sensors": sens, "noise_K": NOISE, "split": split, "group": group, "tag": tag,
                  "tpu_workload": np.array([m[1] for m in meta]), "dies": np.array(dies),
                  "buried": np.array([d != dies[0] for d in dies]), "cell_um": float(stack.size_um[0] / nx), "stack_id": stack.name})
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cs.save(out)
    spec_record = {k: _rel(v) if k.endswith(("_dir", "_path")) and v else v for k, v in asdict(spec).items()}
    info = {
        "sha256": cs.sha256(),
        "cases": cs.N,
        "split": {s: int((split == s).sum()) for s in SPLITS},
        "programs_by_split": {s: sorted(p for p, v in split_of.items() if v == s) for s in SPLITS},
        "normalisation_programs": list(norm_progs),
        "normalisation_median_W": float(med),
        "spec": spec_record,
        "inputs_sha256": dict(sorted(inputs_sha.items())),
        "plumbing_max_dT_K": plumb,
        "seed": SEED,
        "noise_K": NOISE,
        "sensors_per_die": M_PER_DIE,
        "bins_per_die": NBIN * NBIN,
        "peak_rise_K": {d: [float(T[:, i].max((1, 2)).min()), float(T[:, i].max((1, 2)).max())] for i, d in enumerate(dies)},
    }
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(info, fh, indent=1, allow_nan=False)
        fh.write("\n")
    print(json.dumps(info, indent=1))
    return info


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Build G84 (v1) or G109 (v2) benchmark case set.")
    ap.add_argument("out", help="output .npz path")
    ap.add_argument("--v2", action="store_true", help="build G109 v2 (G100 TT TPU, pinned G84 split, train-only norm)")
    ap.add_argument("--cpu-run", default=None, help="CPU activity run dir (G81b format; v2 only)")
    ap.add_argument("--stack", choices=STACKS, default="g71", help="stack: g71 (default), s2, or s4 (v2 only)")
    args = ap.parse_args(argv)
    if (args.cpu_run is not None or args.stack != "g71") and not args.v2:
        ap.error("--cpu-run and --stack require --v2")
    return args


if __name__ == "__main__":
    cli = parse_args()
    main(cli.out, spec_v2(cli.cpu_run, cli.stack) if cli.v2 else spec_v1())
