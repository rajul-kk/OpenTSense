"""F46 dry probe (train/cal only): group-level & activity-class conformal margins and matched-violation guard policy."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds
from opentsense.estimate.calibrate import conformal_q

ALPHA, N_FOLDS, SEEDS, N_BINS = 0.10, 4, (0, 1, 2), 3
TARGET_VIOLS = (0.01, 0.05)
ARMS = ("pooled", "dwr_pool", "dwr_gmax", "act_class", "ctrl_median")
TAGS = {
    "g71_ideal": ("gates/g109/runs/gated/g71.npz", 1),
    "s2_ideal": ("gates/g109/runs/gated/s2.npz", 8),
    "g71_ring": ("gates/g109/runs/amend/g71_p_asap7_ring.npz", 1),
}


def dwr_quantile(scores, groups, alpha):
    """Dunn-Wasserman-Ramdas group-averaged CDF quantile with finite-group level (K+1)(1-alpha)/K."""
    s = np.asarray(scores, dtype=np.float64).ravel()
    g = np.asarray(groups).ravel()
    uniq, inv, cnt = np.unique(g, return_inverse=True, return_counts=True)
    k = len(uniq)
    level = (k + 1) * (1.0 - alpha) / k
    if level > 1.0:
        return float("inf")
    w = 1.0 / (k * cnt[inv])
    order = np.argsort(s, kind="mergesort")
    cw = np.cumsum(w[order])
    idx = int(np.searchsorted(cw, level - 1e-12, side="left"))
    return float(s[order[min(idx, len(s) - 1)]])


def group_max_quantile(scores, groups, alpha):
    """Exact group-simultaneous conformal quantile from each calibration group's maximum score."""
    s = np.asarray(scores, dtype=np.float64).ravel()
    g = np.asarray(groups).ravel()
    gmax = np.array([s[g == u].max() for u in np.unique(g)], dtype=np.float64)
    return conformal_q(gmax, alpha)


def activity_feature(readings, sensors, die):
    """Observable cross-die sensor gradient (buried mean minus top mean); falls back to mean if one die."""
    r = np.asarray(readings, dtype=np.float64)
    s = np.asarray(sensors)
    bur, top = s[:, 0] == die, s[:, 0] == 0
    if die != 0 and bur.any() and top.any():
        return r[:, bur].mean(1) - r[:, top].mean(1)
    return r.mean(1)


def fit_activity_conformal(scores, groups, feat, alpha, n_bins=N_BINS):
    """Fit observable reading-bin edges and per-class quantiles on calibration data only. Returns (edges, qs,
    methods): per bin, "dwr" when the bin has enough groups for a finite DWR quantile, else "pooled_in_bin"
    (conformal_q on the bin's cases) or "dwr_all" (the whole-calibration DWR quantile) as fallbacks."""
    s = np.asarray(scores, dtype=np.float64).ravel()
    g = np.asarray(groups).ravel()
    f = np.asarray(feat, dtype=np.float64).ravel()
    edges = np.quantile(f, np.linspace(0.0, 1.0, n_bins + 1)[1:-1])
    bins = np.digitize(f, edges)
    qs, methods = [], []
    for b in range(n_bins):
        m = bins == b
        q, how = (dwr_quantile(s[m], g[m], alpha), "dwr") if m.any() else (float("inf"), "dwr")
        if not np.isfinite(q) and m.any():
            q, how = conformal_q(s[m], alpha), "pooled_in_bin"
        if not np.isfinite(q):
            q, how = dwr_quantile(s, g, alpha), "dwr_all"
        qs.append(float(q))
        methods.append(how)
    return edges, np.array(qs, dtype=np.float64), methods


def predict_activity_q(feat, edges, qs):
    """Map each test case's observable activity feature to its class-conditional quantile."""
    return np.asarray(qs, dtype=np.float64)[np.digitize(np.asarray(feat, dtype=np.float64), edges)]


def group_splits(groups, n_folds, seed):
    """Disjoint (fit_mask, eval_mask) pairs over whole groups."""
    g = np.asarray(groups)
    fold = group_folds(g, n_folds, seed)
    out = []
    for f in range(n_folds):
        ev = fold == f
        fi = ~ev
        if set(g[fi].tolist()) & set(g[ev].tolist()):
            raise RuntimeError("group leaked across fit and eval masks")
        out.append((fi, ev))
    return out


def matched_violation_throughput(t_true, t_pred, t_lim, target_viol):
    """Highest unthrottled fraction with realised violation <= target_viol (negative margins allowed; G81c)."""
    tt = np.asarray(t_true, dtype=np.float64).ravel()
    tp = np.asarray(t_pred, dtype=np.float64).ravel()
    if not (len(tt) == len(tp) > 0 and np.isfinite(tt).all() and np.isfinite(tp).all()):
        raise ValueError("matched_violation_throughput needs equal-length, non-empty, finite inputs")
    exc = tt > t_lim
    crit = t_lim - tp                                           # margin at which a case flips from unthrottled to throttled
    uniq = np.unique(crit)
    # Try k=0 (no throttling, m=-inf) then each distinct threshold in ascending order
    candidates = [float("-inf")] + uniq.tolist()
    for m in candidates:
        unthrottled = crit >= m if m == float("-inf") else crit > m
        viol = float((unthrottled & exc).mean())
        if viol <= target_viol + 1e-12:
            return {"margin_K": None if m == float("-inf") else float(m),
                    "realised_viol": viol, "throughput": float(unthrottled.mean())}
    return {"margin_K": float(uniq[-1]), "realised_viol": 0.0, "throughput": 0.0}


def unthrottled_at(t_pred, t_lim, margin_k):
    """Cases a guard leaves unthrottled at a margin from matched_violation_throughput (None = no throttling)."""
    crit = t_lim - np.asarray(t_pred, dtype=np.float64).ravel()
    return np.ones(crit.shape, bool) if margin_k is None else crit > margin_k


def _fit_arms(s_cal, g_cal, f_cal, f_ev, alpha):
    """Per-case half-width vector q (len(f_ev),) for each conformal arm, and the act_class bin methods."""
    n = len(f_ev)
    edges, qs, methods = fit_activity_conformal(s_cal, g_cal, f_cal, alpha)
    return {
        "pooled": np.full(n, conformal_q(s_cal, alpha)),
        "dwr_pool": np.full(n, dwr_quantile(s_cal, g_cal, alpha)),
        "dwr_gmax": np.full(n, group_max_quantile(s_cal, g_cal, alpha)),
        "act_class": predict_activity_q(f_ev, edges, qs),
        "ctrl_median": np.full(n, conformal_q(s_cal, 0.50)),
    }, methods


def _nested_oof_seed(cs, tc, die, seed, alpha=ALPHA):
    """Nested 4-fold grouped OOF over train+cal: inner OOF calibrates conformal, outer fold evaluates."""
    g_tc = cs.group[tc]
    feat_tc = activity_feature(cs.readings[tc], cs.sensors, die)
    bur_sens = cs.sensors[:, 0] == die
    raw_pk_tc = cs.readings[tc][:, bur_sens].max(1)
    true_pk_tc = cs.T[tc, die].max((1, 2))
    s_map = np.full(len(tc), np.nan)
    hat_pk = np.full(len(tc), np.nan)
    qs = {a: np.full(len(tc), np.nan) for a in ARMS}
    t_lim_folds, act_methods, resid_ratio = [], [], []
    held = {tv: {"exc": np.zeros(len(tc), bool), "E": np.zeros(len(tc), bool), "R": np.zeros(len(tc), bool)}
            for tv in TARGET_VIOLS}

    for fi, ev in group_splits(g_tc, N_FOLDS, seed):
        dev_i, ev_i = tc[fi], tc[ev]
        g_dev = cs.group[dev_i]
        # Inner grouped OOF inside dev gives genuine out-of-group calibration residuals across all K=12 dev groups
        s_cal = np.full(len(dev_i), np.nan)
        hat_in_pk = np.full(len(dev_i), np.nan)
        for ifi, iev in group_splits(g_dev, N_FOLDS, seed * 10 + 1):
            est_in = REGISTRY["ridge_map"]().fit(cs, dev_i[ifi])
            th_in = est_in.predict(cs.public(dev_i[iev]))["T"][:, die]
            s_cal[iev] = np.abs(cs.T[dev_i[iev], die] - th_in).max((1, 2))
            hat_in_pk[iev] = th_in.max((1, 2))
        est = REGISTRY["ridge_map"]().fit(cs, dev_i)
        th = est.predict(cs.public(ev_i))["T"][:, die]
        s_map[ev] = np.abs(cs.T[ev_i, die] - th).max((1, 2))
        hat_pk[ev] = th.max((1, 2))
        # R2: inner models see 9 of the 12 dev groups; a ratio > 1 means the calibration residuals run larger
        resid_ratio.append(float(np.median(s_cal) / np.median(s_map[ev])))
        arm_q, methods = _fit_arms(s_cal, g_dev, feat_tc[fi], feat_tc[ev], alpha)
        act_methods.append(methods)
        for a in ARMS:
            qs[a][ev] = arm_q[a]
        t_lim_f = float(np.quantile(cs.T[dev_i, die].max((1, 2)), 0.70))
        t_lim_folds.append(t_lim_f)
        # R1: deployable guard - margins chosen on the dev fold's inner OOF predictions, applied to the held-out fold
        for tv in TARGET_VIOLS:
            m_e = matched_violation_throughput(true_pk_tc[fi], hat_in_pk, t_lim_f, tv)["margin_K"]
            m_r = matched_violation_throughput(true_pk_tc[fi], raw_pk_tc[fi], t_lim_f, tv)["margin_K"]
            held[tv]["exc"][ev] = true_pk_tc[ev] > t_lim_f
            held[tv]["E"][ev] = unthrottled_at(hat_pk[ev], t_lim_f, m_e)
            held[tv]["R"][ev] = unthrottled_at(raw_pk_tc[ev], t_lim_f, m_r)

    # Summarise conformal coverage and width (never pooling across tags)
    uniq_g = sorted(set(g_tc.tolist()))
    arms_out = {}
    for a in ARMS:
        cov = (s_map <= qs[a]).astype(np.float64)
        per_g = {g: float(cov[g_tc == g].mean()) for g in uniq_g}
        worst_g = min(per_g, key=per_g.get)
        arms_out[a] = {
            "coverage_overall": float(cov.mean()),
            "coverage_group_mean": float(np.mean(list(per_g.values()))),
            "coverage_group_min": float(per_g[worst_g]),
            "worst_group": worst_g,
            "frac_groups_ge_target": float(np.mean([v >= 1.0 - alpha for v in per_g.values()])),
            "half_width_K": float(np.mean(qs[a])),
            "per_group_cov": per_g,
        }

    # Oracle (reported only): margins swept on the scored OOF cases themselves (limit = median of the fold limits)
    t_lim = float(np.median(t_lim_folds))
    guard = {}
    for tv in TARGET_VIOLS:
        e_res = matched_violation_throughput(true_pk_tc, hat_pk, t_lim, tv)
        r_res = matched_violation_throughput(true_pk_tc, raw_pk_tc, t_lim, tv)
        h = held[tv]
        held_out = {p: {"realised_viol": float((h[p] & h["exc"]).mean()), "throughput": float(h[p].mean())}
                    for p in ("E", "R")}
        guard[f"v{round(tv * 100)}"] = {
            "target_viol": tv, "t_lim_K": t_lim, "E": e_res, "R": r_res,
            "throughput_E_minus_R": float(e_res["throughput"] - r_res["throughput"]),
            "held_out": {**held_out,
                         "throughput_E_minus_R": held_out["E"]["throughput"] - held_out["R"]["throughput"]},
        }
    return {"arms": arms_out, "guard": guard, "act_class_bin_methods": act_methods,
            "inner_over_heldout_median_residual": resid_ratio}


def run_tag(tag):
    """Run 3-seed nested OOF dry probe on one hold-out tag (train/cal only)."""
    t0 = time.perf_counter()
    rel_path, die = TAGS[tag]
    cs = CaseSet.load(str(ROOT / rel_path))
    tc = np.flatnonzero((cs.split == "train") | (cs.split == "cal"))
    if "test" in set(cs.split[tc].tolist()):
        raise RuntimeError(f"{tag}: test split leaked into dry indices")
    per_seed = {s: _nested_oof_seed(cs, tc, die, s) for s in SEEDS}
    summary = {"arms": {}, "guard": {}}
    for a in ARMS:
        summary["arms"][a] = {}
        for k in ("coverage_overall", "coverage_group_mean", "coverage_group_min", "frac_groups_ge_target", "half_width_K"):
            vals = [per_seed[s]["arms"][a][k] for s in SEEDS]
            summary["arms"][a][k] = {"mean": float(np.mean(vals)), "sd": float(np.std(vals, ddof=1)), "per_seed": vals}
        summary["arms"][a]["worst_groups"] = [per_seed[s]["arms"][a]["worst_group"] for s in SEEDS]
    for vk in ("v1", "v5"):
        diffs = [per_seed[s]["guard"][vk]["throughput_E_minus_R"] for s in SEEDS]
        te = [per_seed[s]["guard"][vk]["E"]["throughput"] for s in SEEDS]
        tr = [per_seed[s]["guard"][vk]["R"]["throughput"] for s in SEEDS]
        held = [per_seed[s]["guard"][vk]["held_out"] for s in SEEDS]
        summary["guard"][vk] = {
            "throughput_E": {"mean": float(np.mean(te)), "sd": float(np.std(te, ddof=1))},
            "throughput_R": {"mean": float(np.mean(tr)), "sd": float(np.std(tr, ddof=1))},
            "E_minus_R": {"mean": float(np.mean(diffs)), "sd": float(np.std(diffs, ddof=1)), "per_seed": diffs},
            "held_out": {k: {"mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1)), "per_seed": v}
                         for k, v in (("E_minus_R", [h["throughput_E_minus_R"] for h in held]),
                                      ("viol_E", [h["E"]["realised_viol"] for h in held]),
                                      ("viol_R", [h["R"]["realised_viol"] for h in held]))},
        }
    ratios = [r for s in SEEDS for r in per_seed[s]["inner_over_heldout_median_residual"]]
    summary["inner_over_heldout_median_residual"] = {"min": min(ratios), "max": max(ratios),
                                                      "median": float(np.median(ratios))}
    methods = [m for s in SEEDS for fold in per_seed[s]["act_class_bin_methods"] for m in fold]
    summary["act_class_bin_methods"] = {m: methods.count(m) for m in sorted(set(methods))}
    return {
        "case_path": rel_path, "case_sha256": cs.sha256(), "die": str(cs.dies[die]),
        "n_cases_train_cal": len(tc), "n_groups_train_cal": len(set(cs.group[tc].tolist())),
        "wall_s": round(time.perf_counter() - t0, 2),
        "summary": summary, "per_seed": {str(s): per_seed[s] for s in SEEDS},
    }


def _write_json(obj, path):
    """Atomic UTF-8 LF JSON write with NaN/Inf rejected."""
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, allow_nan=False)
        fh.write("\n")
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", help="Output JSON path")
    ap.add_argument("--tags", default=",".join(TAGS), help="Comma-separated dry tags to run")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    selected = [t for t in a.tags.split(",") if t]
    tags_out = {}
    for tag in selected:
        r = run_tag(tag)
        tags_out[tag] = r
        s = r["summary"]["arms"]
        g5 = r["summary"]["guard"]["v5"]["E_minus_R"]
        print(f"{tag} ({r['wall_s']} s): " + ", ".join(
            f"{arm} cov={s[arm]['coverage_overall']['mean']:.3f} min_g={s[arm]['coverage_group_min']['mean']:.3f} "
            f"q={s[arm]['half_width_K']['mean']:.3f}K" for arm in ARMS), flush=True)
        h5 = r["summary"]["guard"]["v5"]["held_out"]
        print(f"  guard@5% oracle E-R={g5['mean']:+.3f} (sd={g5['sd']:.4f}); held-out E-R="
              f"{h5['E_minus_R']['mean']:+.3f} (sd={h5['E_minus_R']['sd']:.4f}) viol E={h5['viol_E']['mean']:.3f} "
              f"R={h5['viol_R']['mean']:.3f}; inner/held-out residual {r['summary']['inner_over_heldout_median_residual']}; "
              f"act_class bins {r['summary']['act_class_bin_methods']}", flush=True)
    peak_gb = round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e9, 3)
    res = {
        "alpha": ALPHA, "n_folds": N_FOLDS, "seeds": list(SEEDS), "n_bins": N_BINS,
        "tags": tags_out, "wall_s": round(time.perf_counter() - t0, 2), "peak_rss_gb": peak_gb,
        "inputs_sha256": {p: manifest.file_sha256(str(ROOT / p)) for p in [
            "gates/f46/dry/probe.py", "opentsense/estimate/calibrate.py",
            "opentsense/bench/learned.py", "opentsense/bench/cases.py"]},
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    _write_json(res, a.out)
    print(f"done {res['wall_s']} s, peak_rss={peak_gb} GB -> {a.out}", flush=True)


if __name__ == "__main__":
    main()
