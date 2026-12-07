"""F54 dry: G109's v2-g71 case set with its stretched CPU block replaced by a floorplan of real-scale Ibex cores at
their own TT power, scored by G110's estimators on the cal split only.

By superposition (the thermal solve is linear): for each case, dP = floorplan block - G109's stretched block on the
buried die (the dark power outside the block and the TPU die are unchanged), T' = T + solve(dP), readings' =
readings + dT at the sensors (G109's sensor noise kept exactly), buried-die power bins += bins of dP. The stretched
block is rebuilt with G84's formula; it must reproduce G109's stored buried-die bins (the reconstruction check).

Floorplan: 13 x 13 Ibex cores at 76.726 um pitch from the block's lower-left corner (G99's layout, 997 um of G109's
1 mm block). In case (program p, segment s) core k runs p's window floor(s W / 20) + o_k (mod W, W = p's window
count), seeded offsets o_k; a seeded share IDLE_SHARE of cores runs idle windows instead. Core power is the window's
OpenSTA power with dynamic x 900/1400 (the reports carry the 900 ps activity rate, the layout's clock is 1,400 ps)
and leakage as reported, no budget scaling. Arms: `uniform` (core power spread over its square) and `instance`
(the window's 32 x 32 per-instance map, `windows.npz` from parse.py, deposited at real coordinates).

Usage (repo root): python gates/f54/dry/floorplan.py <windows.npz> <out dir>
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from gates.g84 import make_cases  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

G109 = os.path.join(ROOT, "gates", "g109", "runs", "gated", "g71.npz")
CPU = os.path.join(ROOT, "gates", "g81b", "runs", "g109-ibex-tt")
NCORE, PITCH_UM, CLOCK = 13, 76.726, 900 / 1400
IDLE_SHARE, SEED = 0.25, 54
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
METRICS = ("peak_err_K", "rmse_K", "pow_rel")


def stretched_blocks(progs, bs, r0, c0, ny, nx):
    """G84's g71 CPU block per case (zero outside the block): its formula, G109's run and normalisation."""
    info = json.load(open(os.path.splitext(G109)[0] + ".json"))
    g81b = json.load(open(os.path.join(CPU, "result.json")))["programs"]
    med = info["normalisation_median_W"]
    out = []
    for p in progs:
        X = np.loadtxt(os.path.join(CPU, p, "timeline.csv"), delimiter=",")[:, 1:]
        mean_tog = X.sum(1).mean()
        for s in np.array_split(np.arange(len(X)), make_cases.SEGS):
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)
            blk = make_cases.CPU_BLOCK_W * g81b[p]["dyn_W"]["mean"] / med * X[s].sum(1).mean() / mean_tog
            M = np.zeros((ny, nx))
            M[r0:r0 + bs, c0:c0 + bs] = np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * blk
            out.append(M)
    return np.array(out)


def core_maps(W, arm):
    """{program: (n_windows, 32, 32) W} per core at TT clock; `uniform` spreads each window's total evenly."""
    keys = [str(k) for k in W["keys"]]
    m = W["dyn"] * CLOCK + W["leak"]
    if arm == "uniform":
        m = np.repeat(m.sum((1, 2))[:, None, None] / m[0].size, m[0].size).reshape(m.shape)
    out = {}
    for i, k in enumerate(keys):
        out.setdefault(k.split("/")[0], []).append(m[i])
    return {p: np.array(v) for p, v in out.items()}


def floorplan_blocks(progs, maps, cell_um, r0, c0, ny, nx):
    """Floorplan block per case (zero outside the block)."""
    rng = np.random.default_rng(SEED)
    k = NCORE * NCORE
    off = rng.integers(0, 10 ** 6, k)
    idle = rng.random(k) < IDLE_SHARE
    t = (np.arange(32) + 0.5) * PITCH_UM / 32                       # fine-tile centres within a core, um
    out = []
    for p in progs:
        for s in range(make_cases.SEGS):
            M = np.zeros((ny, nx))
            for j in range(k):
                src = "idle" if idle[j] else p
                w = maps[src]
                m = w[(s * len(w) // make_cases.SEGS + off[j]) % len(w)]
                cy, cx = divmod(j, NCORE)
                rows = r0 + ((cy * PITCH_UM + t) // cell_um).astype(int)
                cols = c0 + ((cx * PITCH_UM + t) // cell_um).astype(int)
                np.add.at(M, (rows[:, None], cols[None, :]), m)
            out.append(M)
    return np.array(out)


def score(cs):
    meta = g110._score_seen(cs, NAMES, split="cal")[0]
    s = {n: meta["estimators"][n]["summary"]["bot"]["all"] for n in NAMES}
    return {n: {m: (s[n].get(m) or {}).get("mean_group_median") for m in METRICS} for n in NAMES}


def main(windows, out):
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    base = CaseSet.load(G109)
    a = {k: base.a[k] for k in base.a}
    stack, dies, solve = make_cases.factor()
    nx, ny = stack.grid
    act = np.load(os.path.join(make_cases.G71, "inputs", "maps.npz"))["act3"]
    (r0, c0), (r1, _) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
    bs, cell_um = r1 - r0, float(stack.size_um[0] / nx)
    progs = list(dict.fromkeys(str(g) for g in a["group"]))           # case order = G84's loop order
    old = stretched_blocks(progs, bs, r0, c0, ny, nx)
    bi = dies.index("bot")
    binsum = lambda M: M.reshape(len(M), make_cases.NBIN, ny // make_cases.NBIN, make_cases.NBIN, nx // make_cases.NBIN).sum((2, 4)).reshape(len(M), -1)   # noqa: E731
    dark = binsum(np.where(act, 0.0, 0.4 / (~act).sum())[None])[0]   # G84's dark power, per bin
    res = {"reconstruction_max_abs_W": float(np.abs(binsum(old) + dark - a["P"][:, bi]).max()),
           "block_um": [float(bs * cell_um), NCORE * PITCH_UM], "cell_um": cell_um, "runs": {}}
    res["front"] = {"cal": score(base), "stretched_block_W": [float(old.sum((1, 2)).min()), float(old.sum((1, 2)).max())]}
    print("front", json.dumps(res["front"]), "reconstruction", res["reconstruction_max_abs_W"], flush=True)
    if res["reconstruction_max_abs_W"] > 1e-6:
        raise SystemExit("G84's stretched block is not reproduced; nothing built")
    W = np.load(windows)
    sens = a["sensors"]
    for arm in ("uniform", "instance"):
        new = floorplan_blocks(progs, core_maps(W, arm), cell_um, r0, c0, ny, nx)
        dP = new - old
        dT = np.concatenate([solve([{d: (dP[i] if d == "bot" else np.zeros((ny, nx))) for d in dies}
                                    for i in range(k, min(k + 100, len(dP)))]) for k in range(0, len(dP), 100)])
        b = dict(a)
        b["T"] = (a["T"] + dT).astype(np.float32)
        b["readings"] = a["readings"] + dT[:, sens[:, 0], sens[:, 1], sens[:, 2]]
        P = a["P"].copy(); P[:, bi] += binsum(dP).astype(np.float32); b["P"] = P
        cs = CaseSet(b)
        cs.save(os.path.join(out, f"g71_{arm}.npz"))
        r = {"sha256": cs.sha256(), "block_W": [float(new.sum((1, 2)).min()), float(new.sum((1, 2)).max())],
             "bot_peak_rise_K": [float(b["T"][:, bi].max((1, 2)).min()), float(b["T"][:, bi].max((1, 2)).max())],
             "base_bot_peak_rise_K": [float(a["T"][:, bi].max((1, 2)).min()), float(a["T"][:, bi].max((1, 2)).max())],
             "cal": score(cs), "t_s": round(time.time() - t0, 1)}
        res["runs"][arm] = r
        print(arm, json.dumps(r), flush=True)
        json.dump(res, open(os.path.join(out, "floorplan.json"), "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:3])
