"""F79 dry run: one runaway proof for a range of LVT ibex chips (open3d-thermal a32 B1, ported onto thermal/network.py).

The bound moves linearly with each material's conductivity, which cancels first-order effects; the second-order rest is
bounded cell by cell over the whole box and paid for with extra heat. Leakage width is left at 0: it cancels (draft).
Usage (repo root): python -B gates/f79/range_proof.py <out dir> <c1|b1> [cap K, default 1000] [windows, default k0,k1,k2,k3]
"""
import itertools
import json
import os
import sys
import time

import numpy as np
import scipy.sparse as sp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from opentsense.power import maps  # noqa: E402
from opentsense.power.leaklib import TEMPS  # noqa: E402
from opentsense.stack import model  # noqa: E402
from opentsense.thermal import electrothermal as et, network, runaway  # noqa: E402

RUN, LOC = "gates/g92e/runs/main/asap7_lvt", "../../_build/asap7/asap7-ibex/inst_loc.csv"
STACK, G95 = "configs/stacks/g92b_asap7.yaml", "gates/g95/runs/main/asap7_lvt/sweep_asap7_lvt.json"
MATS = ("silicon", "tim", "copper")
T_HOT, AMB_K, DYN_REL, HTC_REL, K_REL = 358.15, 10.0, 0.1, 0.2, 0.2
FRACTION, OVER, HELD_OUT, SEED = 0.95, 1.05, 16, 7901
EPS_W, EPS_K, MAX_ROUNDS, MAX_BOXES = 1e-9, 1e-6, 12, 600
NEWTON = dict(max_it=400)
C1_RTOL = 1e-3


def load():
    """Network of the stack and G95's cases {window: (instance leakage tables, tile dynamic power, instance tile)}."""
    box, pos = maps.read_locations(LOC)
    net = network.Network(model.load(STACK))
    nx, ny, x0, y0, x1, y1 = net.nx, net.ny, *box
    cases = {}
    for w in [f"k{k}" for k in range(4)]:
        P = {T: maps.read_power(os.path.join(RUN, "power", f"{w}_{T}.txt"))[0] for T in TEMPS}
        names = sorted(n for n in P[25] if n in pos)
        tl = np.array([min(ny - 1, int((pos[n][1] - y0) / (y1 - y0) * ny)) * nx
                       + min(nx - 1, int((pos[n][0] - x0) / (x1 - x0) * nx)) for n in names])
        L = np.array([[P[T][n][2] for T in TEMPS] for n in names])
        d = np.array([P[25][n][0] + P[25][n][1] for n in names])
        cases[w] = (L, np.bincount(tl, weights=d, minlength=nx * ny), tl)
    return net, cases


def parts(net):
    """({material: Laplacian at its nominal k}, film Laplacian, sink diagonal at nominal htc, tile selection matrix)."""
    S = net.matrix(np.zeros_like(net.g))
    Ls = {m: net.matrix(net.k0 * net.g * (net.mat == m)) - S for m in MATS}
    film = net.matrix(net.k0 * net.g * (net.mat == network.FILM)) - S
    t = net.tiles()
    M = sp.csr_matrix((np.ones(len(t)), (np.arange(len(t)), t)), shape=(len(t), net.n))
    return Ls, film, S, M


def reduce(A, M):
    """Tile response matrix M A^-1 M^T and the factor of A."""
    lu = network.factor(A)
    return M @ lu.solve(M.T.toarray()), lu


def upper(R, dyn, lk, base, cap, h=1e-3):
    """(U, P(U)) with base + R P(U) + EPS_K <= U <= cap, or None: Newton from base, then plain fixed-point steps."""
    for newton, its in ((True, 25), (False, 400)):
        T = base.copy()
        for _ in range(its):
            F = base + R @ (dyn + lk.tiles(T)) + 2 * EPS_K - T
            if np.abs(F).max() < EPS_K / 2:
                P = dyn + lk.tiles(T)
                return (T, P) if np.all(base + R @ P + EPS_K <= T) and T.max() <= cap else None
            d = (lk.tiles(T + h) - lk.tiles(T - h)) / (2 * h) if newton else 0
            T = T + (np.linalg.solve(np.eye(len(T)) - R * d, F) if newton else F)
            if not np.isfinite(T).all() or T.max() > cap or T.min() < base.min():
                break
    return None


def remainder(Ls, half, xs, e):
    """Largest heat shortfall per cell over the box that the moving bound x0 + sum(t_p x_p) leaves after its linear part."""
    keys, out = list(half), e.copy()
    for i, p in enumerate(keys):
        out += half[p] ** 2 * np.maximum(0, -(Ls[p] @ xs[p]))
        for q in keys[i + 1:]:
            out += half[p] * half[q] * np.abs(Ls[p] @ xs[q] + Ls[q] @ xs[p])
    return out


def leak_excess(P, T0, slope, lo, hi):
    """Most that leakage exceeds its tangent at T0 anywhere in [lo, hi]: convex on each table segment, so checked at knots."""
    knots = [np.clip(np.full(len(T0), t + 273.15), lo, hi) for t in TEMPS]
    return np.max([P(t) - P(T0) - slope * (t - T0) for t in [lo, hi, *knots]], axis=0)


def box_holds(lk, box, Ls, fixed, M, dyn, amb, cap, hot):
    """'safe' when one moving bound covers every chip in the box (material: (lo, hi) factor), 'runaway' when the middle
    chip has no bound even alone, else 'split'. hot collects the hottest temperature each safe bound used."""
    mid = {m: sum(v) / 2 for m, v in box.items()}
    half = {m: (v[1] - v[0]) / 2 for m, v in box.items()}
    R, lu = reduce(fixed + sum(mid[m] * Ls[m] for m in MATS), M)
    slack = np.full(M.shape[1], EPS_W)
    for i in range(MAX_ROUNDS):
        got = upper(R, dyn, lk, amb + M @ lu.solve(slack), cap)
        if got is None:
            return "split" if i else "runaway"
        x0 = lu.solve(M.T @ got[1] + slack)
        T0 = amb + M @ x0
        slope = (lk.tiles(T0 + 1e-3) - lk.tiles(T0 - 1e-3)) / 2e-3
        G = -np.stack([Ls[m] @ x0 for m in MATS], 1)
        Tp = np.linalg.solve(np.eye(len(T0)) - R * slope, M @ lu.solve(G))
        X = lu.solve(G + M.T @ (slope[:, None] * Tp))
        reach = np.abs(M @ X) @ np.array([half[m] for m in MATS])
        if (T0 + reach).max() > cap:
            return "split"
        e = leak_excess(lk.tiles, T0, slope, T0 - reach, T0 + reach)
        need = remainder(Ls, half, dict(zip(MATS, X.T)), M.T @ e)
        if np.all(slack >= need + EPS_W / 2):
            hot.append(float((T0 + reach).max()))
            return "safe"
        slack = np.maximum(slack, need * 1.05 + EPS_W)
    return "split"


def cover(lk, weight, args):
    """Boxes needed to prove lk's scale for every conductivity within K_REL, halving a box that does not hold; None if not."""
    todo, done, hot = [{m: (1 - K_REL, 1 + K_REL) for m in MATS}], 0, []
    while todo:
        box = todo.pop()
        verdict = box_holds(lk, box, *args, hot)
        done += 1
        if verdict == "runaway" or done + len(todo) >= MAX_BOXES:
            return None, hot
        if verdict == "split":
            m = max(MATS, key=lambda m: (box[m][1] - box[m][0]) * weight[m])
            cut = sum(box[m]) / 2
            todo += [box | {m: (cut, box[m][1])}, box | {m: (box[m][0], cut)}]  # low half next: it is the hotter one
    return done, hot


def window(net, Ls, film, S, M, case, cap, rng):
    """Corner limits, the proof at FRACTION of the worst, the can-fail proof above it, and held-out chips."""
    t0 = time.perf_counter()
    L, dyn, tl = case
    wd, amb, cool = dyn * (1 + DYN_REL), T_HOT + AMB_K, 1 - HTC_REL

    def mk(s):
        return et.LeakModel(TEMPS, L, tl, len(dyn), s)

    def R_of(km):
        return reduce(film + cool * S + sum(km[m] * Ls[m] for m in MATS), M)[0]

    def lim(km):
        return list(runaway.critical_scale(R_of(km), wd, mk, amb, 1e-2, 1e3, 1e-4, T_cap=cap, **NEWTON)[:2])

    one = dict.fromkeys(MATS, 1.0)
    corners = [dict(zip(MATS, c)) for c in itertools.product((1 - K_REL, 1 + K_REL), repeat=len(MATS))]
    found = [lim(km) for km in corners]
    j = min(range(len(found)), key=lambda n: found[n][1])
    R1 = R_of(one)
    weight = {m: float(np.abs((R_of({**one, m: 1 - K_REL}) - R1) @ wd).max()) for m in MATS}
    args = (Ls, film + cool * S, M, wd, np.full(len(dyn), amb), cap)
    row = {"corners": found, "worst_k": corners[j], "worst_chip": found[j][1], "target": FRACTION * found[j][1]}
    t1 = time.perf_counter()
    row["boxes"], row["hot_K"] = cover(mk(row["target"]), weight, args)
    row["proof_s"] = time.perf_counter() - t1
    row["over_boxes"], _ = cover(mk(OVER * found[j][1]), weight, args)
    row["held_out"] = [lim(dict(zip(MATS, 1 + K_REL * rng.uniform(-1, 1, len(MATS))))) for _ in range(HELD_OUT)]
    o = runaway.classify(R_of(corners[j]), wd, mk(1.0), amb, T_cap=cap, **NEWTON)
    row["at_1"] = {"status": o.status, "peak_K": float(o.T.max())}
    return row | {"wall_s": time.perf_counter() - t0}


def c1(net, cases):
    """Nominal chip at G95's hot case: the network's certified bracket against G95's recorded one, per window."""
    Ls, film, S, M = parts(net)
    R = reduce(film + S + sum(Ls.values()), M)[0]
    rec, out = json.load(open(G95))["windows"], {}
    for w, (L, dyn, tl) in cases.items():
        lo, hi, _ = runaway.critical_scale(R, dyn, lambda s: et.LeakModel(TEMPS, L, tl, len(dyn), s), T_HOT,
                                           1e-2, 1e3, 1e-4, **NEWTON)
        g_lo, g_hi = rec[w]["s_lo"], rec[w]["s_hi"]
        out[w] = {"s_lo": lo, "s_hi": hi, "g95": [g_lo, g_hi],
                  "ok": bool(lo <= g_hi * (1 + C1_RTOL) and hi >= g_lo * (1 - C1_RTOL))}
    return out


def main(out, part, cap="1000", wins="k0,k1,k2,k3"):
    """One part, written to <out>/<part>_<cap>.json; b1 keeps finished windows in a .partial.jsonl."""
    os.makedirs(out, exist_ok=True)
    dest = os.path.join(out, f"{part}_{float(cap):g}.json")
    if os.path.exists(dest):
        raise FileExistsError(f"{dest} exists; use a new folder")
    net, cases = load()
    if part == "c1":
        doc = c1(net, cases)
    elif part == "b1":
        pieces, doc = parts(net), {"cap_K": float(cap), "rows": {}}
        with open(dest + ".partial.jsonl", "x", encoding="utf-8") as f:
            for i, w in enumerate(wins.split(",")):
                doc["rows"][w] = r = window(net, *pieces, cases[w], float(cap), np.random.default_rng([SEED, i]))
                print(json.dumps({w: r}), file=f, flush=True)
                print(w, {k: r[k] for k in ("worst_chip", "target", "boxes", "over_boxes", "wall_s")}, flush=True)
    else:
        raise SystemExit(f"part must be c1 or b1, got {part!r}")
    with open(dest + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1, allow_nan=False)
    os.replace(dest + ".tmp", dest)
    if os.path.exists(dest + ".partial.jsonl"):
        os.remove(dest + ".partial.jsonl")


if __name__ == "__main__":
    main(*sys.argv[1:])
