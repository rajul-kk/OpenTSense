"""F66 dry: buried power map error with K rail-domain meters, on the bond family (LOPO) and on moving hotspots.
Usage (opentsense/): python gates/f66/dry/domains.py -> gates/f66/dry/out/domains.json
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


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fs = _load("f62fitset", "gates/f62/dry/fitset.py")
f65 = _load("f65direct", "gates/f65/dry/direct.py")
G71 = "gates/g109/runs/gated/g71.npz"
HOT = "gates/f46/cases/v1/g71_hotspot.npz"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "domains.json")
SEED, SCALES, BLOCKS, REL = 166, (1.0, 5.0), (10, 5, 2), 0.05


def _misfit_var(est, cs, idx):
    return (cs.readings[idx].astype(np.float64) - est.Ptrain @ est.H.T).var(0)


class RefM(BayesRef):
    """bayes_ref with each reading's noise variance raised by the train variance of its binned-model misfit."""

    def fit(self, cs, idx):
        super().fit(cs, idx)
        self.m2 = _misfit_var(self, cs, idx)
        return self

    def posterior_power(self, pub):
        K = self.HCH + np.diag(pub.noise_K ** 2 + self.m2)
        return self.mu + (pub.readings - self.y0) @ cho_solve(cho_factor(K), self.HC)


class DomM(f65.BayesTotal):
    """bayes_dom_K with RefM's misfit-aware reading noise."""

    def fit(self, cs, idx):
        super().fit(cs, idx)
        self.m2 = _misfit_var(self, cs, idx)
        return self

    def posterior_power(self, pub):
        Ha = np.vstack([self.H, self.S])
        K = Ha @ self.C @ Ha.T + np.diag(np.r_[pub.noise_K ** 2 + self.m2, self.sd ** 2])
        y = np.c_[pub.readings - self.y0, self.meas(self.S, self.sd) - self.S @ self.mu]
        return self.mu + y @ cho_solve(cho_factor(K), Ha @ self.C)


def domains(b, nb, bs):
    side = int(round(nb ** 0.5))
    grid = np.arange(nb).reshape(side, side)
    return [b * nb + grid[y:y + bs, x:x + bs].ravel() for y in range(0, side, bs) for x in range(0, side, bs)]


def score(cs, est, b):
    tr, ca = cs.idx("train"), cs.idx("cal")
    est.fit(cs, tr)
    out = est.predict(cs.public(ca))
    m = metrics.per_case(cs.T[ca], out["T"], float(cs.cell_um), cs.P[ca], out["P"])
    side = int(round(cs.P.shape[2] ** 0.5))
    it, ih = cs.P[ca][:, b].argmax(-1), out["P"][:, b].argmax(-1)
    hit = (np.abs(it // side - ih // side) <= 1) & (np.abs(it % side - ih % side) <= 1)
    g = cs.group[ca]
    agg = lambda v: float(np.mean([np.median(v[g == x]) for x in np.unique(g)]))
    return {"pow_rel": agg(m["pow_rel"][:, b]), "peak_bin_hit": float(np.mean([hit[g == x].mean() for x in np.unique(g)]))}


def arms(cs, b, z):
    ca = cs.idx("cal")
    Ptrue = cs.P[ca].astype(np.float64).reshape(len(ca), -1)
    meas = lambda S, sd: Ptrue @ S.T + z[ca][:, :len(S)] * sd
    out = {"bayes_ref": BayesRef(), "bayes_ref_m": RefM()}
    for bs in BLOCKS:
        d = domains(b, cs.P.shape[2], bs)
        out[f"bayes_dom_{len(d)}"] = f65.BayesTotal(d, REL, meas)
        out[f"scaled_dom_{len(d)}"] = f65.ScaledMean(d, REL, meas)
        out[f"bayes_dom_{len(d)}_m"] = DomM(d, REL, meas)
    return out


def run(cs, b, z, splits):
    per = []
    for sp in splits:
        c = CaseSet({**cs.a, "split": sp})
        per.append({n: score(c, e, b) for n, e in arms(c, b, z).items()})
    return {n: {k: float(np.mean([p[n][k] for p in per])) for k in per[0][n]} for n in per[0]}


def lopo(cs):
    return [np.where(cs.group == g, "cal", "train") for g in np.unique(cs.group)]


def hotspot_sets():
    g = fs.train_cal(os.path.join(ROOT, G71))
    h = CaseSet(dict(np.load(os.path.join(ROOT, HOT))))
    assert np.array_equal(g.R, h.R) and np.array_equal(g.sensors, h.sensors) and float(g.noise_K) == float(h.noise_K)
    keys = ("T", "P", "readings", "group", "tag", "tpu_workload")
    a = {**g.a, **{k: np.concatenate([g.a[k], h.a[k]]) for k in keys}}
    a["split"] = np.r_[np.full(len(g.T), "train"), np.full(len(h.T), "cal")]
    both = CaseSet(a)
    lozo = [np.where(both.group == zg, "cal", "train") for zg in sorted(set(h.group.tolist()))]
    return both, [a["split"]], lozo


def main():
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
            z = np.random.default_rng([SEED, ti, int(s)]).standard_normal((len(cs.T), 32))
            rows.append({"tier": tier, "scale": s, **run(cs, b, z, lopo(cs))})
        print(tier, round(time.time() - t0, 1), "s", flush=True)
    for p in (G71, HOT):
        shas[p] = manifest.file_sha256(os.path.join(ROOT, p))
    both, unseen, lozo = hotspot_sets()
    b = int(np.flatnonzero(both.buried)[0])
    z = np.random.default_rng([SEED, 99]).standard_normal((len(both.T), 32))
    hot = {"unseen_zones": run(both, b, z, unseen), "leave_one_zone_out": run(both, b, z, lozo)}
    names = [n for n in rows[0] if n not in ("tier", "scale")]
    A = {n: {k: float(np.median([r[n][k] for r in rows])) for k in rows[0][n]} for n in names}
    gain = lambda d, n: 1 - d[n]["pow_rel"] / d["bayes_ref"]["pow_rel"]
    gA = float(np.median([1 - r["bayes_dom_4"]["pow_rel"] / r["bayes_ref"]["pow_rel"] for r in rows]))
    sA = float(np.median([1 - r["bayes_dom_4"]["pow_rel"] / r["scaled_dom_4"]["pow_rel"] for r in rows]))
    B = hot["unseen_zones"]
    rules = {"1_A_ge_15pct": gA >= 0.15, "1_B_ge_25pct": gain(B, "bayes_dom_4") >= 0.25,
             "2_A_vs_scaled_ge_10pct": sA >= 0.10,
             "2_B_vs_scaled_ge_10pct": 1 - B["bayes_dom_4"]["pow_rel"] / B["scaled_dom_4"]["pow_rel"] >= 0.10}
    res = {"inputs_sha256": shas, "seed": SEED, "rows_A": rows, "A_median": A, "A_gain_dom4": gA,
           "A_dom4_vs_scaled": sA, "B": hot, "rules": rules, "advance": all(rules.values()),
           "wall_s": round(time.time() - t0, 1)}
    manifest.write_json(res, OUT)
    for label, d in (("A (median over cells)", A), ("B unseen zones", B), ("B leave one zone out", hot["leave_one_zone_out"])):
        print(label)
        for n, v in d.items():
            print(f"  {n:14} pow_rel {v['pow_rel']:.3f}  peak_bin_hit {v['peak_bin_hit']:.2f}  gain {gain(d, n):+.3f}")
    print("rules", rules, "advance", res["advance"])


if __name__ == "__main__":
    main()
