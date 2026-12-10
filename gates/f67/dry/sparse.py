"""F67 dry: sparse hotspot model (background + one blob on the buried die) with rail-domain meters.
Usage (opentsense/): python gates/f67/dry/sparse.py -> gates/f67/dry/out/sparse.json
"""
import importlib.util
import os
import sys
import time

import numpy as np
from scipy.linalg import cholesky, solve_triangular

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench.learned import BayesRef  # noqa: E402

_spec = importlib.util.spec_from_file_location("f66dom", os.path.join(ROOT, "gates", "f66", "dry", "domains.py"))
dom = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dom)
fs = dom.fs
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "sparse.json")
SHAPES = ((1, 1), (1, 2), (2, 1), (2, 2))


def blobs(side):
    out = []
    for h, w in SHAPES:
        for y in range(side - h + 1):
            for x in range(side - w + 1):
                v = np.zeros((side, side))
                v[y:y + h, x:x + w] = 1.0 / (h * w)
                out.append(v.ravel())
    return np.array(out)


def nnls2(X, t):
    """Per candidate: min ||t - X c||, c >= 0, for X (n_cand, n, 2); returns (coefs, residual^2)."""
    G = np.einsum("kni,knj->kij", X, X)
    g = np.einsum("kni,n->ki", X, t)
    best_c, best_r = np.zeros((len(X), 2)), np.full(len(X), t @ t)
    det = G[:, 0, 0] * G[:, 1, 1] - G[:, 0, 1] ** 2
    c2 = np.stack([G[:, 1, 1] * g[:, 0] - G[:, 0, 1] * g[:, 1], G[:, 0, 0] * g[:, 1] - G[:, 0, 1] * g[:, 0]], 1)
    c2 /= np.where(np.abs(det) > 1e-300, det, np.inf)[:, None]
    tries = [c2]
    for i in (0, 1):
        c = np.zeros((len(X), 2))
        c[:, i] = np.maximum(g[:, i] / np.maximum(G[:, i, i], 1e-300), 0)
        tries.append(c)
    for c in tries:
        ok = (c >= 0).all(1)
        r = ((t[None] - np.einsum("kni,ki->kn", X, c)) ** 2).sum(1)
        better = ok & (r < best_r)
        best_c[better], best_r[better] = c[better], r[better]
    return best_c, best_r


class Sparse(BayesRef):
    """Buried die = a * train mean + h * one blob; top die marginalised with its Gaussian prior; optional meters."""

    def __init__(self, domains=None, rel=0.05, meas=None):
        super().__init__()
        self.domains, self.rel, self.meas = domains or [], rel, meas

    def fit(self, cs, idx):
        super().fit(cs, idx)
        D, nb = cs.P.shape[1:]
        self.b = int(np.flatnonzero(cs.buried)[0])
        self.bs = slice(self.b * nb, (self.b + 1) * nb)
        top = np.ones(D * nb, bool)
        top[self.bs] = False
        m2 = dom._misfit_var(self, cs, idx)
        Ht = self.H[:, top]
        self.Sig = Ht @ self.C[np.ix_(top, top)] @ Ht.T + np.diag(float(cs.noise_K) ** 2 + m2)
        self.L = cholesky(self.Sig, lower=True)
        self.Hb = self.H[:, self.bs]
        self.mub = self.mu[self.bs]
        self.B = blobs(int(round(nb ** 0.5)))
        self.S = np.zeros((len(self.domains), D * nb))
        for i, d in enumerate(self.domains):
            self.S[i, d] = 1.0
        self.sd = self.rel * (self.S @ self.mu) if self.domains else np.zeros(0)
        Sb = self.S[:, self.bs]
        w =lambda M: np.vstack([solve_triangular(self.L, self.Hb @ M.T, lower=True), (Sb @ M.T) / self.sd[:, None]])
        self.Xmu = w(self.mub[None])[:, 0]
        self.Xb = w(self.B).T
        return self

    def posterior_power(self, pub):
        out = np.repeat(self.mu[None], len(pub.readings), 0)
        meas = self.meas(self.S, self.sd) if self.domains else np.zeros((len(pub.readings), 0))
        X = np.stack([np.repeat(self.Xmu[None], len(self.Xb), 0), self.Xb], 2)
        for i, y in enumerate(pub.readings):
            t = np.r_[solve_triangular(self.L, y - self.y0 + self.Hb @ self.mub, lower=True), meas[i] / self.sd]
            c, r = nnls2(X, t)
            k = int(r.argmin())
            out[i, self.bs] = c[k, 0] * self.mub + c[k, 1] * self.B[k]
        return out


def arms(cs, b, z):
    ca = cs.idx("cal")
    Ptrue = cs.P[ca].astype(np.float64).reshape(len(ca), -1)
    meas = lambda S, sd: Ptrue @ S.T + z[ca][:, :len(S)] * sd
    q = dom.domains(b, cs.P.shape[2], 5)
    return {"bayes_ref_m": dom.RefM(), "bayes_dom_4_m": dom.DomM(q, dom.REL, meas),
            "scaled_dom_4": dom.f65.ScaledMean(q, dom.REL, meas), "sparse": Sparse(),
            "sparse_dom_4": Sparse(q, dom.REL, meas)}


def main():
    dom.arms = arms
    t0 = time.time()
    rows, shas = [], {}
    for ti, tier in enumerate(fs.TIERS):
        path = os.path.join(ROOT, fs.CASES.format(tier))
        shas[fs.CASES.format(tier)] = manifest.file_sha256(path)
        base = fs.train_cal(path)
        b = int(np.flatnonzero(base.buried)[0])
        T_bot = np.load(fs.TBOT.format(tier))["T_bot"]
        for s in dom.SCALES:
            cs = fs.scaled(base, b, s, T_bot)
            z = np.random.default_rng([dom.SEED, ti, int(s)]).standard_normal((len(cs.T), 32))
            rows.append({"tier": tier, "scale": s, **dom.run(cs, b, z, dom.lopo(cs))})
        print(tier, round(time.time() - t0, 1), "s", flush=True)
    for p in (dom.G71, dom.HOT):
        shas[p] = manifest.file_sha256(os.path.join(ROOT, p))
    both, unseen, lozo = dom.hotspot_sets()
    b = int(np.flatnonzero(both.buried)[0])
    z = np.random.default_rng([dom.SEED, 99]).standard_normal((len(both.T), 32))
    B = {"unseen_zones": dom.run(both, b, z, unseen), "leave_one_zone_out": dom.run(both, b, z, lozo)}
    names = [n for n in rows[0] if n not in ("tier", "scale")]
    A = {n: {k: float(np.median([r[n][k] for r in rows])) for k in rows[0][n]} for n in names}
    U = B["unseen_zones"]
    pr = lambda d, n: d[n]["pow_rel"]
    a_ratio = float(np.median([r["sparse_dom_4"]["pow_rel"] / r["bayes_dom_4_m"]["pow_rel"] for r in rows]))
    rules = {"1_B_10pct_below_meters_alone": pr(U, "sparse_dom_4") <= 0.9 * pr(U, "scaled_dom_4"),
             "2_B_25pct_below_bayes_dom_4_m": pr(U, "sparse_dom_4") <= 0.75 * pr(U, "bayes_dom_4_m"),
             "3_A_within_10pct_of_bayes_dom_4_m": a_ratio <= 1.10}
    res = {"inputs_sha256": shas, "seed": dom.SEED, "rows_A": rows, "A_median": A, "A_sparse_over_bayes": a_ratio,
           "B": B, "rules": rules, "advance": all(rules.values()), "wall_s": round(time.time() - t0, 1)}
    manifest.write_json(res, OUT)
    for label, d in (("A (median over cells)", A), ("B unseen zones", U), ("B leave one zone out", B["leave_one_zone_out"])):
        print(label)
        for n, v in d.items():
            print(f"  {n:14} pow_rel {v['pow_rel']:.3f}  peak_bin_hit {v['peak_bin_hit']:.2f}")
    print("A sparse_dom_4 / bayes_dom_4_m median", round(a_ratio, 3))
    print("rules", rules, "advance", res["advance"])


if __name__ == "__main__":
    main()
