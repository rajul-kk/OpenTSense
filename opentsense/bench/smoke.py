"""End-to-end smoke test: a tiny G71 case set solved natively on G71's captured PACT matrix, then scored.

CLI (repo root): python -m opentsense.bench.smoke   -> prints the case-set and score sha256s that tests pin
"""
import hashlib
import json
import os

import numpy as np
import scipy.sparse as sp

from ..stack import model
from ..thermal import native
from .cases import CaseSet
from .report import score

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STACK = os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml")
OPERATOR = os.path.join(ROOT, "gates", "g71", "runs", "main", "3d", "operator", "pact.A.npz")
NBIN, GROUPS, PER_GROUP, SENSORS, NOISE_K, SEED = 2, 8, 5, 6, 0.05, 0
ESTIMATORS = ["average", "field_model", "bayes_power", "ridge_map"]


def _digest(values):
    """sha256 of the values rounded to 1e-6, so BLAS thread counts that change the last bits keep the pin."""
    v = np.round(np.concatenate([np.ravel(np.asarray(x, np.float64)) for x in values]), 6) + 0.0   # + 0.0: no -0
    return hashlib.sha256(v.tobytes()).hexdigest()


def build():
    """Tiny case set: 8 groups x 5 cases, 2 x 2 power bins per die, uniform power within each bin."""
    stack = model.load(STACK)
    nx, ny = stack.grid
    dies = [d.name for d in stack.dies]
    solve = native.solver(stack, sp.load_npz(OPERATOR))
    bh, bw = ny // NBIN, nx // NBIN
    bins = [(slice(r * bh, (r + 1) * bh), slice(c * bw, (c + 1) * bw)) for r in range(NBIN) for c in range(NBIN)]
    nb = len(bins)

    def maps(p):
        """(D, nb) W -> {die: (ny, nx) W map}."""
        out = {}
        for i, d in enumerate(dies):
            M = np.zeros((ny, nx))
            for (rs, cs), w in zip(bins, p[i]):
                M[rs, cs] = w / (bh * bw)
            out[d] = M
        return out

    rng = np.random.default_rng(SEED)
    group = np.repeat(np.arange(GROUPS), PER_GROUP)
    P = rng.uniform(0.1, 1.0, (GROUPS, len(dies), nb))[group] * rng.uniform(0.8, 1.2, (len(group), len(dies), nb))
    T = solve([maps(p) for p in P])
    basis = [maps(np.eye(len(dies) * nb)[k].reshape(len(dies), nb)) for k in range(len(dies) * nb)]
    R = solve(basis)
    sensors = np.stack([rng.integers(0, len(dies), SENSORS), rng.integers(0, ny, SENSORS), rng.integers(0, nx, SENSORS)], 1)
    readings = T[:, sensors[:, 0], sensors[:, 1], sensors[:, 2]] + rng.normal(0, NOISE_K, (len(group), SENSORS))
    split = np.where(group < 5, "train", np.where(group < 6, "cal", "test"))
    return CaseSet(dict(T=T, P=P, R=R, readings=readings, sensors=sensors, noise_K=NOISE_K, split=split,
                        group=np.array([f"g{g}" for g in group]), tag=np.full(len(group), "smoke"),
                        dies=np.array(dies), buried=np.array([d == "bot" for d in dies]),
                        cell_um=float(stack.size_um[0] / nx), stack_id="g71_3d"))


def run():
    """{case_sha256, score_sha256, peak_err_K per estimator on the buried die}."""
    cs = build()
    res, _ = score(cs, ESTIMATORS, n_boot=200)
    s = {n: {d: {k: (v or {}).get("mean_group_median", np.nan) for k, v in e["summary"][d]["all"].items()}
             for d in e["summary"]} for n, e in res["estimators"].items()}
    flat = [s[n][d][k] for n in sorted(s) for d in sorted(s[n]) for k in sorted(s[n][d])]
    return {"case_sha256": _digest([cs.T, cs.R, cs.readings]), "score_sha256": _digest([np.nan_to_num(flat, nan=-1.0)]),
            "peak_err_K": {n: s[n]["bot"]["peak_err_K"] for n in ESTIMATORS}}


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
