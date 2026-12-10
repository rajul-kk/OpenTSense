"""F65 dry: buried power map error with direct rail power readings (per die or per domain) added to bayes_ref.
Usage (opentsense/): python gates/f65/dry/direct.py [--lopo] -> gates/f65/dry/out/direct[_lopo].json
"""
import importlib.util
import os
import sys
import time

import numpy as np
from scipy.linalg import cho_factor, cho_solve

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import metrics  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.learned import BayesRef  # noqa: E402

_spec = importlib.util.spec_from_file_location("f62fitset", os.path.join(ROOT, "gates", "f62", "dry", "fitset.py"))
fs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fs)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "direct{}.json")
SEED, SCALES = 165, (1.0, 5.0)
KEYS = ("pow_rel", "total_rel", "peak_err_K")


class Mean(BayesRef):
    def posterior_power(self, pub):
        return np.repeat(self.mu[None], len(pub.readings), 0)


class BayesTotal(BayesRef):
    """bayes_ref plus one reading per rail domain: sum of its bins (+ noise sd = rel x its train mean)."""

    def __init__(self, domains, rel, meas):
        super().__init__()
        self.domains, self.rel, self.meas = domains, rel, meas

    def fit(self, cs, idx):
        super().fit(cs, idx)
        self.S = np.zeros((len(self.domains), len(self.mu)))
        for i, d in enumerate(self.domains):
            self.S[i, d] = 1.0
        self.sd = self.rel * (self.S @ self.mu)
        return self

    def posterior_power(self, pub):
        Ha = np.vstack([self.H, self.S])
        K = Ha @ self.C @ Ha.T + np.diag(np.r_[np.full(len(self.H), pub.noise_K ** 2), self.sd ** 2])
        y = np.c_[pub.readings - self.y0, self.meas(self.S, self.sd) - self.S @ self.mu]
        return self.mu + y @ cho_solve(cho_factor(K), Ha @ self.C)


class ScaledMean(BayesTotal):
    """Training-mean shape of each domain scaled to its measured total; no thermal readings."""

    def posterior_power(self, pub):
        p = np.repeat(self.mu[None], len(pub.readings), 0)
        m = self.meas(self.S, self.sd)
        for i, d in enumerate(self.domains):
            p[:, d] *= (m[:, i] / self.mu[d].sum())[:, None]
        return p


def evaluate(cs, est, b):
    tr, ca = cs.idx("train"), cs.idx("cal")
    est.fit(cs, tr)
    out = est.predict(cs.public(ca))
    m = metrics.per_case(cs.T[ca], out["T"], float(cs.cell_um), cs.P[ca], out["P"])
    g = cs.group[ca]
    return {k: float(np.mean([np.median(m[k][g == x, b]) for x in np.unique(g)])) for k in KEYS}


def arms(cs, b, z):
    ca = cs.idx("cal")
    Ptrue = cs.P[ca].astype(np.float64).reshape(len(ca), -1)
    meas = lambda S, sd: Ptrue @ S.T + z[ca][:, :len(S)] * sd
    nb = cs.P.shape[2]
    die = [np.arange(d * nb, (d + 1) * nb) for d in range(cs.P.shape[1])]
    side = int(round(nb ** 0.5))
    grid = np.arange(nb).reshape(side, side)
    h = side // 2
    quads = [b * nb + grid[ys, xs].ravel() for ys in (slice(0, h), slice(h, side)) for xs in (slice(0, h), slice(h, side))]
    return {"mean": Mean(), "bayes_ref": BayesRef(), "scaled_mean": ScaledMean([die[b]], 0.05, meas),
            "bayes_tot_1": BayesTotal([die[b]], 0.01, meas), "bayes_tot_5": BayesTotal([die[b]], 0.05, meas),
            "bayes_tot_10": BayesTotal([die[b]], 0.10, meas), "bayes_tot2_5": BayesTotal(die, 0.05, meas),
            "bayes_quad_5": BayesTotal(quads, 0.05, meas), "scaled_quad_5": ScaledMean(quads, 0.05, meas)}


def cell(cs, b, z, lopo):
    if not lopo:
        return {n: evaluate(cs, e, b) for n, e in arms(cs, b, z).items()}
    per = []
    for gx in np.unique(cs.group):
        c = CaseSet({**cs.a, "split": np.where(cs.group == gx, "cal", "train")})
        per.append({n: evaluate(c, e, b) for n, e in arms(c, b, z).items()})
    return {n: {k: float(np.mean([p[n][k] for p in per])) for k in KEYS} for n in per[0]}


def main(lopo):
    t0 = time.time()
    rows, shas = [], {}
    for ti, tier in enumerate(fs.TIERS):
        path = os.path.join(ROOT, fs.CASES.format(tier))
        shas[fs.CASES.format(tier)] = manifest.file_sha256(path)
        base = fs.train_cal(path)
        b = int(np.flatnonzero(base.buried)[0])
        T_bot = np.load(fs.TBOT.format(tier))["T_bot"]
        for s in SCALES:
            cs = fs.scaled(base, b, s, T_bot)
            z = np.random.default_rng([SEED, ti, int(s)]).standard_normal((len(cs.T), 8))
            rows.append({"tier": tier, "scale": s, **cell(cs, b, z, lopo)})
        print(tier, round(time.time() - t0, 1), "s", flush=True)
    pr = lambda n: np.array([r[n]["pow_rel"] for r in rows])
    tot5 = pr("bayes_tot_5")
    rules = {"1a_below_mean_ge_12": int((tot5 < pr("mean")).sum()) >= 12,
             "1b_median_25pct_below_bayes_ref": float(np.median(1 - tot5 / pr("bayes_ref"))) >= 0.25,
             "2_10pct_below_scaled_mean_ge_12": int((tot5 <= 0.9 * pr("scaled_mean")).sum()) >= 12}
    names = [n for n in rows[0] if n not in ("tier", "scale")]
    summary = {n: {k: float(np.median([r[n][k] for r in rows])) for k in KEYS} for n in names}
    gain = {n: float(np.median(1 - pr(n) / pr("bayes_ref"))) for n in names}
    res = {"inputs_sha256": shas, "seed": SEED, "lopo": lopo, "rows": rows, "median_over_cells": summary,
           "median_gain_vs_bayes_ref": gain, "cells_tot5_below_mean": int((tot5 < pr("mean")).sum()),
           "cells_tot5_10pct_below_scaled_mean": int((tot5 <= 0.9 * pr("scaled_mean")).sum()),
           "rules": rules, "wall_s": round(time.time() - t0, 1)}
    manifest.write_json(res, OUT.format("_lopo" if lopo else ""))
    for n, v in summary.items():
        print(f"{n:14} " + "  ".join(f"{k} {x:.3f}" for k, x in v.items()) + f"  gain {gain[n]:+.3f}")
    print("rules", rules)


if __name__ == "__main__":
    main("--lopo" in sys.argv[1:])
