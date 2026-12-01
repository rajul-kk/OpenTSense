"""Parametric power map for a DRAM die in an HBM-style stack (G93a)."""
import numpy as np


def layout(shape, banks=(2, 4), gap=1, strip_frac=0.15):
    """Integer label map: -1 periphery, -2 TSV/IO strip, k >= 0 bank k. shape = (ny, nx) cells."""
    ny, nx = shape
    lab = np.full(shape, -1)
    s = max(1, int(round(strip_frac * ny)))
    s0 = (ny - s) // 2
    lab[s0:s0 + s, :] = -2
    br, bc = banks
    halves = [(0, s0), (s0 + s, ny)]
    k = 0
    for a, b in halves:
        rows = np.array_split(np.arange(a, b), br)
        for rr in rows:
            for cc in np.array_split(np.arange(nx), bc):
                r0, r1 = rr[0] + (gap if rr[0] > a else 0), rr[-1] + 1 - gap
                c0, c1 = cc[0] + (gap if cc[0] > 0 else 0), cc[-1] + 1 - gap
                if not (r1 > r0 and c1 > c0):
                    raise ValueError(f"grid {shape} too small: bank {k} gets no cells with banks={banks}, gap={gap}")
                lab[r0:r1, c0:c1] = k
                k += 1
    return lab


def die_map(shape, background_W, active_W, io_W, banks=(2, 4), gap=1, strip_frac=0.15, mix=None, seed=None):
    """(ny, nx) power map in W; `mix` is the per-bank share of active_W."""
    lab = layout(shape, banks, gap, strip_frac)
    nb = lab.max() + 1
    if mix is None:
        mix = np.random.default_rng(seed).dirichlet(np.full(nb, 2.0))
    mix = np.asarray(mix, float)
    if len(mix) != nb or not np.isclose(mix.sum(), 1.0):
        raise ValueError("mix must have one share per bank and sum to 1")
    P = np.full(shape, background_W / lab.size)
    for k in range(nb):
        m = lab == k
        P[m] += active_W * mix[k] / m.sum()
    io = lab == -2
    P[io] += io_W / io.sum()
    return P


def window_maps(shape, bank_J, io_J, window_s, banks=(1, 4), gap=1, strip_frac=0.15):
    """(nw, ny, nx) power maps in W from per-window memory energies (G81e: `power.dramenergy.windows`)."""
    lab = layout(shape, banks, gap, strip_frac)
    bank_J = np.atleast_2d(np.asarray(bank_J, float))
    nw, nb = bank_J.shape
    if lab.max() + 1 != nb:
        raise ValueError(f"layout has {lab.max() + 1} banks, energies have {nb}")
    io_J = np.asarray(io_J, float).reshape(nw)
    dt = np.broadcast_to(np.asarray(window_s, float), (nw,))
    P = np.zeros((nw,) + tuple(shape))
    for k in range(nb):
        m = lab == k
        P[:, m] += (bank_J[:, k] / dt / m.sum())[:, None]
    io = lab == -2
    P[:, io] += (io_J / dt / io.sum())[:, None]
    return P
