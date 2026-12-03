"""F44 (G85) dry floor: grouped 5-fold CV inside train on each bond tier's g71 case set. Never test.

    python gates/f44/dry_floor.py OUT_DIR [tier ...]

Per tier and fold seed (0, 1, 2), G110's out-of-fold scorer (`gates/g110/dry/floor.py::oof`) gives one prediction
per train case. One unit = one (tier, seed) npz; done units are skipped (A17). `summary.json` holds, per tier and
die, each estimator's mean-over-groups score, the paired cross-tier contrast `tier - r13` with its SD across fold
seeds (the floor), and the DFS per die from the tier's bin operator, the train power covariance and the noise.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from gates.f44.capture_bond import TIERS
from gates.g110.dry.floor import FIELDS, group_means, oof
from opentsense import manifest
from opentsense.bench.cases import CaseSet

NAMES = ("average", "field_model", "bayes_power", "bayes_ref", "ridge_map")
SEEDS = (0, 1, 2)
KEYS = ("peak_err_K", "pow_rel")
BASE = "r13"


def dfs_per_die(cs):
    """Degrees of freedom for signal per die: tr(K H) over that die's bins, prior = train power covariance."""
    tr = cs.idx("train")
    P = cs.P[tr].reshape(len(tr), -1).astype(float)              # (n, D * bins)
    C = np.cov(P, rowvar=False)
    s = cs.sensors
    R = cs.R.astype(float)                                         # (D * bins, D, ny, nx)
    H = R[:, s[:, 0], s[:, 1], s[:, 2]].T                          # (sensors, D * bins)
    K = C @ H.T @ np.linalg.inv(H @ C @ H.T + float(cs.noise_K) ** 2 * np.eye(len(H)))
    KH = K @ H
    nb = P.shape[1] // len(cs.dies)
    return {d: float(np.trace(KH[i * nb:(i + 1) * nb, i * nb:(i + 1) * nb])) for i, d in enumerate(cs.dies)}


def cv_unit(cs, f, seed):
    """Out-of-fold scores of `cs` at fold `seed`, cached in `f` with the case sha that made them (A17)."""
    sha = cs.sha256()
    if not f.exists():
        t0 = time.perf_counter()
        per, _ = oof(cs, NAMES, seed)
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, case_sha256=sha, **{f"{n}/{k}": v for n, m in per.items() for k, v in m.items()})
        os.replace(tmp, f)
        print(f"{f.stem}: {time.perf_counter() - t0:.0f} s", flush=True)
    with np.load(f) as z:
        if "case_sha256" not in z or str(z["case_sha256"]) != sha:
            raise ValueError(f"{f}: cached unit is not pinned to case set {sha[:12]}; use a new OUT_DIR")
        return {n: {k: z[f"{n}/{k}"] for k in FIELDS} for n in NAMES}


def load_paired(tiers):
    """Case sets per tier, after checking the base reproduces G109's g71 set and every tier shares its train rows,
    groups, sites and power (A2/A4): only the operator may differ."""
    with open(HERE / "runs" / "cases" / f"{BASE}.tier.json", encoding="utf-8") as fh:
        if not json.load(fh).get("reproduces_g109_g71"):
            raise ValueError(f"{BASE} does not reproduce G109's gated g71 case set")
    cases = {t: CaseSet.load(HERE / "runs" / "cases" / f"{t}.npz") for t in tiers}
    b = cases[BASE]
    tr = b.idx("train")
    for t, cs in cases.items():
        if not (np.array_equal(cs.split, b.split) and np.array_equal(cs.group[tr], b.group[tr])
                and np.array_equal(cs.sensors, b.sensors) and np.array_equal(cs.P[tr], b.P[tr])):
            raise ValueError(f"{t}: train cases differ from {BASE} beyond the operator")
    return cases


def group_vec(u, n, k, i, groups):
    g = group_means(u[n][k][:, i], groups)
    return np.array([g[x] for x in sorted(g)])


def boot_ci(d, reps=10_000, seed=0):
    """95% group-bootstrap interval of the mean of per-group differences d."""
    rng = np.random.default_rng(seed)
    m = d[rng.integers(0, len(d), (reps, len(d)))].mean(1)
    return [float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))]


def rank_trends(xs, ys):
    """Spearman of ys[k] against xs[k] per key; keys where either side is constant have no rank trend and are
    left out (e.g. `average`'s power error ignores the operator, so it is the same on every tier)."""
    return {k: float(spearmanr(xs[k], y)[0]) for k, y in ys.items() if np.ptp(y) > 0 and np.ptp(xs[k]) > 0}


def paired(ua, ub, n, k, i, groups):
    """a - b by fold seed (seed -> unit dicts): diff of seed-averaged group medians, its SD across seeds (the
    floor), the between-program SD and the group-bootstrap 95% CI."""
    per_seed = [group_vec(ua[sd], n, k, i, groups).mean() - group_vec(ub[sd], n, k, i, groups).mean() for sd in SEEDS]
    gd = np.mean([group_vec(ua[sd], n, k, i, groups) for sd in SEEDS], 0) - \
        np.mean([group_vec(ub[sd], n, k, i, groups) for sd in SEEDS], 0)
    return {"diff": float(gd.mean()), "floor_sd": float(np.std(per_seed, ddof=1)),
            "between_program_sd": float(gd.std(ddof=1)), "ci95": boot_ci(gd)}


def main(out, tiers):
    os.makedirs(out, exist_ok=True)
    tiers = [BASE] + [t for t in tiers if t != BASE]
    cases = load_paired(tiers)
    groups = cases[BASE].group[cases[BASE].idx("train")]
    units = {t: {sd: cv_unit(cs, Path(out) / f"{t}_seed{sd}.npz", sd) for sd in SEEDS} for t, cs in cases.items()}
    dies = list(cases[BASE].dies)
    summary = {"base": BASE, "groups": len(np.unique(groups)),
               "floor_note": "floor_sd = SD over 3 fold seeds of the paired tier - base contrast (fold assignment "
                             "only; same programs and noise draw); ci95 = group bootstrap over train programs",
               "tiers": {}}
    for t, cs in cases.items():
        row = {"r_mm2K_per_W": TIERS[t][0], "bond_um": TIERS[t][1], "case_set_sha256": cs.sha256(),
               "dfs": dfs_per_die(cs), "score": {}, "vs_base": {}}
        for k in KEYS:
            for i, d in enumerate(dies):
                for n in NAMES:
                    if n == "field_model" and k == "pow_rel":   # field_model predicts no power
                        continue
                    gt = np.mean([group_vec(units[t][sd], n, k, i, groups) for sd in SEEDS], 0)
                    row["score"][f"{n}/{d}/{k}"] = float(gt.mean())
                    if t != BASE:
                        row["vs_base"][f"{n}/{d}/{k}"] = paired(units[t], units[BASE], n, k, i, groups)
        summary["tiers"][t] = row
    # owner decision 2 (24 Nov): each thick tier with a thin twin gets its own paired thick - thin floor
    summary["thin_pairs"] = {
        f"{t}-{t}_thin": {f"{n}/{d}/pow_rel": paired(units[t], units[f"{t}_thin"], n, "pow_rel", i, groups)
                          for i, d in enumerate(dies) for n in NAMES if n != "field_model"}
        for t in cases if f"{t}_thin" in cases}
    thick = [t for t in tiers if TIERS[t][1] == TIERS[BASE][1]]
    r = [TIERS[t][0] for t in thick]
    if len(thick) < 3:   # too few tiers for a rank trend
        thick = []
    series = {key: [summary["tiers"][t]["score"][key] for t in thick] for key in summary["tiers"][BASE]["score"]}
    pow_keys = [f"{n}/{d}/pow_rel" for n in NAMES if n != "field_model" for d in dies]
    trends = {"trend_spearman_vs_R": ({k: r for k in series}, series),
              "dfs_vs_error_spearman": ({k: [summary["tiers"][t]["dfs"][k.split("/")[1]] for t in thick]
                                         for k in pow_keys}, {k: series[k] for k in pow_keys})}
    for name, (xs, ys) in trends.items():
        summary[name] = rank_trends(xs, ys) if thick else {}
        summary[f"{name}_constant"] = sorted(set(ys) - set(summary[name])) if thick else []
    tmp = Path(out) / "summary.json.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(summary, fh, indent=1, allow_nan=False)
    os.replace(tmp, Path(out) / "summary.json")
    manifest.write(str(Path(out) / "manifest.json"), {"script": "gates/f44/dry_floor.py", "seeds": list(SEEDS),
                                                    "estimators": list(NAMES), "tiers": list(tiers)})
    print("wrote", Path(out) / "summary.json", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:] or list(TIERS))
