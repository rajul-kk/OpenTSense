"""Benchmark case sets from loaded inputs: the G84/G109 v2 recipe for the G71 two-die stack and the seeded S2 stack.

The recipe is G84's (`gates/g84/make_cases.py`), covering only G109's g71 and seeded s2 paths at cpu_scale 1 (not
s4, dram_dir or cpu_scale). This copy takes arrays, not paths, so new work can build
case sets without gate imports. `assemble` draws the powers; `finish` solves them and adds bins, sensors and noise.
One rng stream (seed 84) runs through both, in G84's order, so the content sha256 matches G109's sets.
"""
import numpy as np
import scipy.sparse.linalg as sla

from ..estimate.placement import uniform_grid
from ..thermal import response
from ..thermal.run import SUPERLU
from .cases import CaseSet

SEED, SEGS, NOISE, M_PER_DIE, NBIN = 84, 20, 0.1, 8, 10
CPU_BLOCK_W, TPU_BLOCK_W = 1.0719, 6.9360          # G71 seed-0 block powers (cpu_s0 - 0.4 W dark, tpu_s0 - 0.4 W dark)
TPU_WORKLOADS = ("W1", "W2", "W3")
SPLITS = ("train", "cal", "test")


def make_solver(stack, A, src):
    """(dies, solve) for operator A: solve(list of {die: (ny, nx) W}) -> (n, D, ny, nx) rise."""
    nx, ny = stack.grid
    lu = sla.splu(A.tocsc(), **SUPERLU)
    dies = [d.name for d in stack.dies]

    def solve(powers):
        B = np.zeros((A.shape[0], len(powers)))
        for j, p in enumerate(powers):
            r = response.rhs(stack, p, src); B[:len(r), j] = r
        X = lu.solve(B)
        out = np.zeros((len(powers), len(dies), ny, nx))
        for i, d in enumerate(dies):
            out[:, i] = X[src[d] * nx * ny:(src[d] + 1) * nx * ny].T.reshape(-1, ny, nx)[:, ::-1]
        return out
    return dies, solve


def resample(M, ny, nx=None):
    """Area-weighted resample of (ky, kx) map M to (ny, nx), keeping its total."""
    nx = ny if nx is None else nx
    ky, kx = M.shape
    return (np.kron(M, np.ones((ny, nx))) / (ny * nx)).reshape(ny, ky, nx, kx).sum((1, 3))


def bin_slices(i0, i1, j0, j1, nbin=NBIN):
    """nbin x nbin (row_slice, col_slice) partitioning powered silicon [i0:i1, j0:j1] via np.array_split."""
    rs = [slice(int(a[0]), int(a[-1]) + 1) for a in np.array_split(np.arange(i0, i1), nbin)]
    cs = [slice(int(a[0]), int(a[-1]) + 1) for a in np.array_split(np.arange(j0, j1), nbin)]
    return [(r, c) for r in rs for c in cs]


def split_from_pin(pinned, progs):
    """(program -> split, train programs) from a pinned {split: [programs]}; normalisation is on train only."""
    split_of = {p: s for s in SPLITS for p in pinned[s]}
    if sorted(split_of) != sorted(progs) or sum(len(pinned[s]) for s in SPLITS) != len(progs):
        raise ValueError("the pinned split must hold every program exactly once")
    return split_of, sorted(p for p in progs if split_of[p] == "train")


def assemble(dies, grid, cpu, norm_progs, rng, g71=None, s2=None):
    """(powers, P_bins, meta) per program x segment; cpu {prog: (dyn W, timeline)}, g71 {act, tpu} or s2 {P_nom, box}."""
    nx, ny = grid
    progs = sorted(cpu)
    med = np.median([cpu[p][0] for p in norm_progs])
    if g71 is not None:
        act = g71["act"]
        (r0, c0), (r1, c1) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
        bs, dark = r1 - r0, np.where(act, 0.0, 0.4 / (~act).sum())
        tpu = {w: resample(g71["tpu"][w], bs, bs) for w in TPU_WORKLOADS}
        tpu_rel = {w: tpu[w].sum() / tpu["W1"].sum() for w in tpu}
        cpu_budget = CPU_BLOCK_W
    else:
        P_nom, (i0, i1, j0, j1) = s2["P_nom"], s2["box"]
        dy, dx, bins = i1 - i0, j1 - j0, bin_slices(i0, i1, j0, j1)
        cpu_budget = float(P_nom["base"].sum())
    powers, P_bins, meta = [], [], []
    for p in progs:
        dyn, X = cpu[p]
        segs = np.array_split(np.arange(len(X)), SEGS)
        mean_tog = X.sum(1).mean()
        for s in segs:
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)   # idle asleep: no toggles, 0 W
            cpu_block = cpu_budget * dyn / med * X[s].sum(1).mean() / mean_tog
            if g71 is not None:
                cm = dark.copy(); cm[r0:r1, c0:c1] += np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * cpu_block
                w = TPU_WORKLOADS[rng.integers(3)]
                t = dark.copy(); t[r0:r1, c0:c1] += tpu[w] / tpu[w].sum() * TPU_BLOCK_W * tpu_rel[w] * rng.uniform(0.9, 1.1)
                powers.append({"top": t, "bot": cm})
                P_bins.append([M.reshape(NBIN, ny // NBIN, NBIN, nx // NBIN).sum((1, 3)).ravel() for M in (t, cm)])
            else:
                base = np.zeros((ny, nx)); base[i0:i1, j0:j1] = resample(share, dy, dx) * cpu_block
                pm = {d: P_nom[d] * rng.uniform(0.85, 1.15) for d in dies if d != "base"} | {"base": base}
                powers.append(pm); w = "dram"
                P_bins.append([[pm[d][r, c].sum() for r, c in bins] for d in dies])
            meta.append((p, w))
    return powers, P_bins, meta


def finish(dies, grid, solve, powers, P_bins, meta, split_of, rng, box, crop, stack_id, cell_um):
    """CaseSet from assembled powers: solve, bin operator R, 8 sensors per die, readings with N(0, NOISE^2) noise.

    box = (i0, i1, j0, j1) powered silicon; crop keeps only it in T and R (S stacks), so air cells don't dilute metrics.
    """
    nx, ny = grid
    i0, i1, j0, j1 = box
    dy, dx, bins = i1 - i0, j1 - j0, bin_slices(i0, i1, j0, j1)
    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])
    basis = []
    for d in dies:
        for r, c in bins:
            M = np.zeros((ny, nx)); M[r, c] = 1.0 / ((r.stop - r.start) * (c.stop - c.start))
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])
    sites = [divmod(int(s), dx) for s in uniform_grid((dy, dx), M_PER_DIE, offset=0.5)]
    sens = np.array([(i, i0 + r, j0 + c) for i in range(len(dies)) for r, c in sites])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0, NOISE, (len(T), len(sens)))
    if crop:
        T, R = T[..., i0:i1, j0:j1], R[..., i0:i1, j0:j1]
        sens = sens - np.array([0, i0, j0])
    group = np.array([m[0] for m in meta])
    split = np.array([split_of[g] for g in group])
    return CaseSet({"T": T.astype(np.float32), "P": np.array(P_bins, np.float32), "R": R.astype(np.float32),
                    "readings": readings, "sensors": sens, "noise_K": NOISE, "split": split, "group": group,
                    "tag": np.where(split == "test", "unseen-workload", "seen-group"),
                    "tpu_workload": np.array([m[1] for m in meta]), "dies": np.array(dies),
                    "buried": np.array([d != dies[0] for d in dies]), "cell_um": cell_um, "stack_id": stack_id})
