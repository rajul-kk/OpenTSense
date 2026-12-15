"""F74 leakage tier (D14, D16, D17): each case's leakage-temperature operating point at 85 C on its 200-bin operator,
true power dyn + leak, and its certified runaway scale, re-read by the same chip -> <out>/<tag>_<profile>.npz plus
<out>/build_leak.json. Leakage is G95's ASAP7 LVT ibex curve at SHARE of each die's train-row mean dynamic power,
uniform over the die's bins and taken at each bin's temperature with its power spread evenly over the bin. Test temperatures go to the .npz only.
Usage (from opentsense/): python gates/f74/leak.py <out dir>
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f74 import build
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.readings import read_chip
from opentsense.thermal import electrothermal as et, runaway

LINEAR = ROOT / "gates/f74/cases"
G95 = ROOT / "opentsense/data/g95_lvt_k0.npz"
T_REF_C, T_AMB_K = 85.0, 358.15
HOT = {"g71_3d": "g71_3d_hot", "f74_fresh": "f74_fresh_hot"}     # copies of the stack configs at T_AMB_K
TAGS = ("fresh-workload", "fresh-hotspot", "fresh-stack", "fresh-all")
NEWTON = {"max_it": 400}                                          # G95's settings


def curve():
    """G95's table temperatures (C), total leakage relative to T_REF_C, and leakage/dynamic at T_REF_C."""
    with np.load(G95) as g:
        tC, L, dyn = g["temps_C"], g["leak"].sum(0), g["dyn"].sum()
    ref = np.interp(T_REF_C, tC, L)
    return tC, L / ref, float(ref / dyn)


def bin_operator(R):
    """(n_bins, n_bins) bin-mean temperature per watt in each bin, from R (n_bins, dies, ny, nx) of unit-sum bins."""
    nb, nd, ny, nx = R.shape
    side = math.isqrt(nb // nd)
    return R.reshape(nb, nd, side, ny // side, side, nx // side).mean((3, 5)).reshape(nb, nb).T


def scale_bracket(blk, dyn, make, lo=1e-2, hi=1e4, rtol=1e-3):
    """(s_lo, s_hi): s_lo has a certified operating point, s_hi runs away; bisection stops early at an uncertified s."""
    def status(s):
        return runaway.classify(blk, dyn, make(s), T_AMB_K, **NEWTON).status
    if status(lo) != "converged" or status(hi) != "runaway":
        raise RuntimeError(f"bracket [{lo:g}, {hi:g}] does not contain the boundary")
    while hi / lo - 1 > rtol:
        mid = np.sqrt(lo * hi)
        st = status(mid)
        if st == "not_converged":
            break
        lo, hi = (mid, hi) if st == "converged" else (lo, mid)
    return lo, hi


def apply(cs):
    """cs with leakage at its operating point: T, P = dyn + leak, P_dyn, runaway_scale (certified) and _hi, hot stack."""
    tC, rel, share = curve()
    R = cs.R.astype(np.float64)
    blk, nb = bin_operator(R), R.shape[0]
    anchor = np.repeat(share * cs.P[cs.idx("train")].astype(np.float64).sum(2).mean(0) / cs.P.shape[2], cs.P.shape[2])
    tab = anchor[:, None] * rel[None, :]

    def make(s):
        return et.LeakModel(tC, tab, np.arange(nb), nb, s)
    leak, lo, hi = np.empty((cs.N, nb)), np.empty(cs.N), np.empty(cs.N)
    for k in range(cs.N):
        dyn = cs.P[k].reshape(-1).astype(np.float64)
        o = runaway.classify(blk, dyn, make(1.0), T_AMB_K, **NEWTON)
        if o.status != "converged":
            sys.exit(f"case {k}: no certified operating point ({o.status})")
        leak[k] = make(1.0).tiles(o.T)
        lo[k], hi[k] = scale_bracket(blk, dyn, make)
    dT = np.tensordot(leak, R, 1)
    return CaseSet({**cs.a, "T": (cs.T + dT).astype(np.float32), "P": (cs.P + leak.reshape(cs.P.shape)).astype(np.float32),
                    "P_dyn": cs.P, "runaway_scale": lo, "runaway_scale_hi": hi, "stack_id": HOT[str(cs.stack_id)]})


def main(out_dir):
    t0 = time.perf_counter()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rec = {k: v for f in ("build.json", "build_all.json")
           for k, v in json.loads((LINEAR / f).read_text())["case_sets_sha256"].items()}
    built, train = {}, {}
    for tag in TAGS:
        src = {p: CaseSet.load(LINEAR / f"{tag}_{p}.npz") for p in build.PROFILES}
        for p, cs in src.items():
            if cs.sha256() != rec[f"{tag}_{p}.npz"]:
                sys.exit(f"{tag}_{p}: sha256 differs from the build record")
            if not (np.array_equal(cs.T, src[build.PROFILES[0]].T) and np.array_equal(cs.P, src[build.PROFILES[0]].P)):
                sys.exit(f"{tag}_{p}: T or P differs between profiles")
        hot = apply(src[build.PROFILES[0]])
        tr = hot.idx("train")
        train[tag] = {"runaway_scale_min": float(hot.runaway_scale[tr].min()),
                      "runaway_scale_median": float(np.median(hot.runaway_scale[tr])),
                      "leak_share_median": float(np.median(((hot.P - hot.P_dyn).sum((1, 2)) / hot.P.sum((1, 2)))[tr]))}
        for p in build.PROFILES:
            path = out / f"{tag}_{p}.npz"
            read_chip(hot, p, build.CHIP_SEED)[0].save(path)
            built[path.name] = CaseSet.load(path).sha256()
        print(tag, train[tag], flush=True)
    share = curve()[2]
    summary = {"case_sets_sha256": built, "linear_sha256": rec, "train_rows": train, "share": share,
               "T_amb_K": T_AMB_K, "T_ref_C": T_REF_C, "g95_sha256": manifest.file_sha256(str(G95)),
               "chip_seed": build.CHIP_SEED, "wall_s": round(time.perf_counter() - t0, 1)}
    manifest.write_json(summary, str(out / "build_leak.json"))


if __name__ == "__main__":
    main(sys.argv[1])
