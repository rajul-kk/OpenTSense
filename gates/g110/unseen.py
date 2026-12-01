"""G110 unseen-stack contract: nominal bins, Matérn 3/2 and carried-density priors, and zero-train scoring."""
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.g84 import make_cases as mc
from gates.g93 import stacks
from opentsense.bench import metrics, score
from opentsense.bench.learned import FixedPrior, FixedTikhonov

IBEX_DIE = {"g71": "bot", "s2": "base", "s4": "mid"}
TPU_DIES = {"g71": ("top",), "s4": ("top", "bot")}


def nominal_bins(stack):
    """(D, 100) nominal bin power (W) from the stack/floorplan config, never from case files."""
    if stack == "g71":
        with np.load(ROOT / "gates/g71/inputs/maps.npz") as z:
            return np.array([z[k].reshape(mc.NBIN, 6, mc.NBIN, 6).sum((1, 3)).ravel() for k in ("tpu_s0", "cpu_s0")])
    meta = json.loads((ROOT / f"gates/g109/runs/op-{stack}/meta.json").read_text(encoding="utf-8"))
    st, P_nom = stacks.build(stack, meta["cell_um"])
    j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
    bins = mc.bin_slices(i0, i1, j0, j1)
    area = np.array([(r.stop - r.start) * (c.stop - c.start) for r, c in bins], np.float64)
    # make_cases replaces these dies' floorplan maps with Ibex/TPU power at the floorplan's total (Neon Task T #1)
    swapped = {IBEX_DIE[stack], *TPU_DIES.get(stack, ())}
    return np.array([P_nom[d.name].sum() * area / area.sum() if d.name in swapped
                     else [P_nom[d.name][r, c].sum() for r, c in bins] for d in st.dies], dtype=np.float64)


def matern_C(mu_die, ell):
    """Matérn 3/2 covariance on 10x10 bin centres in die fractions, with prior SD = nominal bin power."""
    # shortcut: index-fraction centres, off by up to about half a cell where bins are uneven (S4); upgrade if S4's mid
    # die is ever primary on hotspot distance.
    c = (np.arange(mc.NBIN) + 0.5) / mc.NBIN
    rr, cc = np.meshgrid(c, c, indexing="ij")
    pts = np.column_stack([rr.ravel(), cc.ravel()])
    d = np.hypot(pts[:, None, 0] - pts[None, :, 0], pts[:, None, 1] - pts[None, :, 1])
    x = np.sqrt(3.0) * d / float(ell)
    K = (1.0 + x) * np.exp(-x)
    return np.outer(mu_die, mu_die) * K


def carried_C(P_src_train, mu_src_nominal, mu_tgt_nominal, lw=False):
    """Scale-free relative covariance cov(P_src)/outer(mu_src, mu_src) scaled to target nominal bin powers."""
    if lw:
        from sklearn.covariance import ledoit_wolf
        cov = ledoit_wolf(np.asarray(P_src_train, np.float64))[0]
    else:
        cov = np.cov(np.asarray(P_src_train, np.float64), rowvar=False)
    return cov / np.outer(mu_src_nominal, mu_src_nominal) * np.outer(mu_tgt_nominal, mu_tgt_nominal)


def _source_die(target, die, src_stack):
    if die == IBEX_DIE.get(target) and src_stack in IBEX_DIE:
        return IBEX_DIE[src_stack]
    if die in TPU_DIES.get(target, ()) and src_stack == "g71":
        return "top"
    return None


def estimators_for(target, dies, ell, src_stack, src_cs, src_idx):
    """Build the 5 unseen-stack estimators for `target` from `src_stack`'s training cases `src_idx`."""
    src_idx = np.asarray(src_idx, int)
    if "test" in src_cs.split[src_idx]:
        raise ValueError("source indices must not contain test cases")
    mu_tgt = nominal_bins(target)
    mu_src = nominal_bins(src_stack)
    mu_flat = mu_tgt.ravel()
    src_dies = [str(d) for d in src_cs.dies]
    matern_blocks = [matern_C(mu_tgt[i], ell) for i in range(len(dies))]

    def carried_blocks(lw):
        out = []
        for i, d in enumerate(dies):
            sd = _source_die(target, str(d), src_stack)
            if sd is None:
                out.append(matern_blocks[i])
            else:
                si = src_dies.index(sd)
                out.append(carried_C(src_cs.P[src_idx, si], mu_src[si], mu_tgt[i], lw=lw))
        return block_diag(*out)

    n = len(mu_flat)
    return [
        FixedPrior("nominal", mu_flat, np.zeros((n, n))),
        FixedPrior(f"matern_l{ell:g}", mu_flat, block_diag(*matern_blocks)),
        FixedTikhonov("tikhonov_nominal", mu_flat),
        FixedPrior("bayes_carried", mu_flat, carried_blocks(False)),
        FixedPrior("bayes_lw_carried", mu_flat, carried_blocks(True)),
    ]


def score_zero_train(cs, ests, idx, sealed=False):
    """Fit each estimator with empty idx, predict cs.public(idx), and return (summaries, per_case)."""
    idx = np.asarray(idx, int)
    if not sealed and "test" in cs.split[idx]:
        raise ValueError("score_zero_train refuses test indices without sealed=True")
    pub = cs.public(idx)
    empty = np.empty(0, int)
    summaries, per = {}, {}
    for est in ests:
        out = est.fit(cs, empty).predict(pub)
        m = metrics.per_case(cs.T[idx], out["T"], float(cs.cell_um), cs.P[idx], out.get("P"))
        summaries[est.name] = score._summarise(m, cs.dies, cs.group[idx], cs.tag[idx])
        per[est.name] = m
    return summaries, per


def input_paths(stack):
    """Non-case-set files read by nominal_bins(stack), for sha pinning."""
    if stack == "g71":
        return [os.path.join("gates/g71/inputs/maps.npz")]
    return [f"gates/g109/runs/op-{stack}/meta.json", "gates/g93/stacks.py"]
