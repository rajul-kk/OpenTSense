"""F74 sealed Part 3 scorer: the leakage tier's 16 files (cases_leak/), each scored once on its test rows (draft
"Development reference", "Coverage", "Verdict rules"). Per estimator, primary metric, tag and profile: non-inferiority against the
matched development reference (upper end of the two-sided 90% group bootstrap below the margin), the comparison with
the best classical baseline (paired Wilcoxon on group medians and group bootstrap, descriptive), and coverage
of ridge_map's dwr_pool band per file. Inputs are read from the pinned dry/leak/ records; the case files must match
build_leak.json.
Usage (from opentsense/): python gates/f74/evaluate.py <out dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gates.f46.dry import probe
from gates.f74 import build
from gates.f74.dry import aa
from gates.f74.dry.best_classical import REFS
from gates.f74.dry.floor import PRIMARY
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY
from opentsense.bench.score import score

HERE = Path(__file__).resolve().parent
TAGS = {"fresh-workload": "unseen-workload", "fresh-hotspot": "unseen-hotspot", "fresh-stack": "unseen-workload",
        "fresh-all": "unseen-workload"}
MARGIN_MIN = {"unseen-workload": aa.MARGIN,                                  # D11, as the A/A check ran
              "unseen-hotspot": {"peak_err_K": 1.75, "pow_rel": 0.08}}       # D12
MLP_SEEDS = ("mlp", "mlp_s1", "mlp_s2")
NO_VERDICT = {*aa.EXCLUDED, *MLP_SEEDS}                                      # D8 exclusions; seeds as mlp_3seed
N_BOOT, SEED, CAL_FOLDS = 10_000, 0, 4
CASES, DRY = "cases_leak", "dry/leak"                                       # the leakage tier (D14)


def load(name):
    return json.loads((HERE / name).read_text())


def check_case(name, cs, sha):
    """Refuse a case file whose hash differs from the build record's."""
    if cs.sha256() != sha:
        sys.exit(f"{name}: sha256 differs from the build record")


def group_medians(cs, names):
    """{estimator: {metric: {group: median on the buried die}}} on the test rows, plus mlp_3seed (F54: the mean of the
    seeds' group medians)."""
    _, per = score(cs, names, split="test", baseline=None, estimators={e: REGISTRY[e]() for e in names})
    g, bur = cs.group[cs.idx("test")], int(np.flatnonzero(cs.buried)[0])
    out = {}
    for e in names:
        out[e] = {}
        for k in PRIMARY:
            v = per[e][k][:, bur]
            if not np.isfinite(v).all() and (e, k) != ("field_model", "pow_rel"):   # field_model has no power
                sys.exit(f"{e} {k}: non-finite error: INVALID")
            med, _ = metrics.group_stats(v, g)
            out[e][k] = {str(q): float(x) for q, x in med.items()} or None
    if set(MLP_SEEDS) <= set(names):
        out["mlp_3seed"] = {k: {q: float(np.mean([out[s][k][q] for s in MLP_SEEDS])) for q in out["mlp"][k]}
                            for k in PRIMARY}
    return out, g


def floor_sd(floors, fname, e, k):
    """The cell's dry floor SD (mlp_3seed: SD over fold seeds of the seeds' mean)."""
    est = floors[fname]["estimators"]
    if e == "mlp_3seed":
        v = np.mean([est[s][k]["per_seed"] for s in MLP_SEEDS], axis=0)
        return float(np.std(v, ddof=1))
    return est[e][k]["floor_sd"] or 0.0


def reference(devref, ref, prof, e, k):
    """The matched development reference's group medians for one cell."""
    def one(p, name):
        return list((devref[f"{p}_{prof}"]["estimators"][name][k] or {}).values())
    if e == "mlp_3seed":
        return [float(np.mean(x)) for p in REFS[ref] for x in zip(*(one(p, s) for s in MLP_SEEDS))]
    return [v for p in REFS[ref] for v in one(p, e)]


def coverage(cs, die, level):
    """ridge_map's dwr_pool and ctrl_median coverage on the test rows, calibrated on 4-fold out-of-fold errors over
    all train groups (F46's run), mean over F46's 3 seeds."""
    tr, te = cs.idx("train"), cs.idx("test")
    fit = REGISTRY["ridge_map"]().fit(cs, tr)
    s = np.abs(cs.T[te, die] - fit.predict(cs.public(te))["T"][:, die]).max((1, 2))
    feat_tr = probe.activity_feature(cs.readings[tr], cs.sensors, die)
    feat_te = probe.activity_feature(cs.readings[te], cs.sensors, die)
    g_te, cov = cs.group[te], {"dwr_pool": [], "ctrl_median": []}
    for seed in probe.SEEDS:
        s_cal = np.full(len(tr), np.nan)
        for fi, ev in probe.group_splits(cs.group[tr], CAL_FOLDS, seed):
            th = REGISTRY["ridge_map"]().fit(cs, tr[fi]).predict(cs.public(tr[ev]))["T"][:, die]
            s_cal[ev] = np.abs(cs.T[tr[ev], die] - th).max((1, 2))
        q, _ = probe._fit_arms(s_cal, cs.group[tr], feat_tr, feat_te, probe.ALPHA)
        if not (np.isfinite(s).all() and np.isfinite(s_cal).all() and all(np.isfinite(q[a]).all() for a in cov)):
            sys.exit("ridge_map: non-finite error or half-width: INVALID")
        for a in cov:
            c = (s <= q[a]).astype(float)
            cov[a].append(float(np.mean([c[g_te == u].mean() for u in np.unique(g_te)])))
    res = {a: float(np.mean(v)) for a, v in cov.items()}
    holds = bool(res["ctrl_median"] < level)
    return {**res, "level": float(level), "control_holds": holds,
            "pass": bool(res["dwr_pool"] >= level) if holds else None}      # None: INCONCLUSIVE


def main(out):
    devref, best = load(f"{DRY}/devref.json")["sets"], load(f"{DRY}/best_classical.json")["best"]
    floors = {**load(f"{DRY}/floor_a.json")["files"], **load(f"{DRY}/floor_b.json")["files"]}
    cov_dry = load(f"{DRY}/coverage.json")["files"]
    sha = load(f"{CASES}/build_leak.json")["case_sets_sha256"]
    names = list(REGISTRY)
    cells, comps, covs, meds = [], [], {}, {}
    for tag, ref in TAGS.items():
        for prof in build.PROFILES:
            fname = f"{tag}_{prof}.npz"
            twin = fname.replace("fresh-hotspot", "fresh-workload")   # same train rows, same floors
            cs = CaseSet.load(HERE / CASES / fname)
            check_case(fname, cs, sha[fname])
            med, g = group_medians(cs, names)
            meds[fname] = med
            sd = cov_dry[twin]["arms"]["dwr_pool"]["sd"]
            covs[fname] = coverage(cs, int(np.flatnonzero(cs.buried)[0]),
                                   max(0.75, 0.90 - np.sqrt(0.09 / len(np.unique(g))) - 3 * sd))
            for e in [*names, "mlp_3seed"]:
                if e in NO_VERDICT:
                    continue
                for k in PRIMARY:
                    if not med[e][k]:
                        continue
                    margin = max(MARGIN_MIN[ref][k], 3 * floor_sd(floors, twin, e, k))
                    up, diff = aa.upper90(list(med[e][k].values()), reference(devref, ref, prof, e, k),
                                       np.random.default_rng(SEED))
                    cells.append({"tag": tag, "profile": prof, "estimator": e, "metric": k, "diff": diff,
                                  "upper90": up, "margin": margin, "pass": up < margin})
                    b = best[f"{ref}|{prof}|{k}"]["estimator"]
                    if e != b:
                        keys = sorted(med[e][k])
                        a, z = (np.array([med[x][k][q] for q in keys]) for x in (e, b))
                        d = a - z
                        comps.append({"tag": tag, "profile": prof, "estimator": e, "baseline": b, "metric": k,
                                      "wilcoxon_p": float(wilcoxon(d).pvalue) if d.any() else 1.0,
                                      **metrics.bootstrap_diff(a, z, np.array(keys), N_BOOT, SEED)})
    verdicts = {}
    for tag in TAGS:
        for e in sorted({c["estimator"] for c in cells if c["tag"] == tag}):
            mine = [c for c in cells if c["tag"] == tag and c["estimator"] == e]
            verdicts[f"{tag}|{e}"] = {"cells": len(mine), "pass": all(c["pass"] for c in mine)}
    res = {"non_inferiority": cells, "verdicts": verdicts, "baseline_comparison": comps, "coverage": covs,
           "group_medians": meds,
           "margins_min": MARGIN_MIN, "n_boot": N_BOOT, "seed": SEED}
    Path(out).mkdir(parents=True, exist_ok=True)
    manifest.write_json(res, str(Path(out) / "result.json"))
    print(sum(v["pass"] for v in verdicts.values()), "of", len(verdicts), "estimator-tag verdicts pass")


if __name__ == "__main__":
    main(sys.argv[1])
