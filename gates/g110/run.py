"""G110 sealed evaluation runner: ideal + realistic gated contrasts, unseen S4, cva6, g71_swapped, and variants."""
import gc
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.g110 import unseen
from opentsense import manifest
from opentsense.bench import metrics, score
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY

FULL_ESTS = (
    "average", "field_model", "bayes_power", "bayes_lw", "bayes_ref",
    "ridge_map", "ridge_map_a10000", "mlp", "mlp_s1", "mlp_s2",
)
SWEEP_ESTS = ("average", "field_model", "bayes_power", "bayes_lw", "bayes_ref", "ridge_map", "mlp")
MLP_SEEDS = ("mlp", "mlp_s1", "mlp_s2")
PRIMARY_DIE = {"g71": "bot", "s2": "base", "s4": "mid"}
MATERN_ELL = 0.2
N_BOOT = 10000

# Frozen rerun-floor SDs from gates/g110/dry/floor-v1-summary.json (A9).
FLOOR_SD = {
    ("1a", "g71"): 0.01036858962673753,
    ("1a", "s2"): 0.0207784783570313,
    ("1b", "g71"): 0.0005550826989908135,
    ("1b", "s2"): 0.0004829249764029813,
    ("2", "g71"): 0.03687313976503519,
    ("2", "s2"): 0.08551925657053892,
    ("ctrl_ridge", "g71"): 0.019092052741209162,
    ("ctrl_ridge", "s2"): 0.21218453510434532,
}

# Pinned CaseSet SHAs from G109 gated & amend records (A2).
PINNED_SHAS = {
    "gates/g109/runs/gated/g71.npz": "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f",
    "gates/g109/runs/gated/s2.npz": "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32",
    "gates/g109/runs/gated/s4.npz": "78c630bb897e9c31fb1ca9e402d75cfffe561b065c3a73e8ff3abd5497891b6d",
    "gates/g109/runs/amend/cva6.npz": "68fe61519c762dd94999b05df0959ef80cfea792599d9fec4a0b1e2557783e39",
    "gates/g109/runs/amend/g71_swapped.npz": "794ea0ab732176768ab3d5d767c2dc274b5a9ee3023132540088cccb57b9a2d8",
    "gates/g109/runs/amend/g71_p_asap7_ring.npz": "bf5988e634b6dfca57b0d1ff7b90124ba67789bc3794a693320fbfed01cf27b8",
    "gates/g109/runs/amend/s2_p_asap7_ring.npz": "177edcd49f037539eeeb2ad477c3fb391cc175710a5835868d02c0b9e0109ea9",
    "gates/g109/runs/amend/s4_p_asap7_ring.npz": "6f4fa16dce2f22393658a8a354c7a4a5d07bcdedb323d4da36fb979a954a1a16",
}

SEEN_SWEEP = {
    "g71": ("u4", "u16", "nobur8", "keepout8", "p_ihp_ring", "p_ihp_dvbe_1pt", "p_ihp_dvbe_2pt"),
    "s2": ("u4", "u16", "nobur8", "p_ihp_ring", "p_ihp_dvbe_1pt", "p_ihp_dvbe_2pt"),
}
S4_SWEEP = ("u4", "u16", "nobur8", "p_ihp_ring", "p_ihp_dvbe_1pt", "p_ihp_dvbe_2pt")


def _write_json_atomic(obj, path):
    """Write UTF-8 LF JSON atomically so crashes never leave truncated records (A17)."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, allow_nan=False)
        fh.write("\n")
    os.replace(tmp, path)


def _sanitise_json(obj):
    """Replace NaN/Inf floats with None for strict JSON (allow_nan=False)."""
    if isinstance(obj, dict):
        return {k: _sanitise_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitise_json(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if np.isfinite(v) else None
    if isinstance(obj, np.integer):
        return int(obj)
    return obj


def group_medians(values, groups):
    """Per-group medians via metrics.group_stats."""
    med, _ = metrics.group_stats(values, groups)
    return med


def bootstrap_from_group_medians(ga, gb, n_boot=N_BOOT, seed=0):
    """Group bootstrap of mean_g(ga[g] - gb[g]), exact match to metrics.bootstrap_diff."""
    keys = sorted(set(ga) & set(gb))
    d = np.array([ga[k] - gb[k] for k in keys], dtype=np.float64)
    rng = np.random.default_rng(seed)
    boots = d[rng.integers(0, len(d), (n_boot, len(d)))].mean(1)
    return {
        "diff": float(d.mean()),
        "ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
        "p": float(min(1.0, 2.0 * min((boots <= 0).mean(), (boots >= 0).mean()))),
        "groups": len(d),
        "n_boot": n_boot,
        "seed": seed,
    }


def mlp3_group_medians(per, metric, die_i, groups):
    """Mean over the 3 MLP seeds of each seed's per-group median (matches dry/floor.py)."""
    by_seed = [group_medians(per[s][metric][:, die_i], groups) for s in MLP_SEEDS]
    keys = sorted(set.intersection(*(set(m) for m in by_seed)))
    return {k: float(np.mean([m[k] for m in by_seed])) for k in keys}


def classify_contrast(boot, floor_sd=None, k=3.0):
    """Classify a contrast as holds, ties, or inconclusive per Decision 19."""
    lo, hi = boot["ci95"]
    excludes_zero = (lo > 0.0) or (hi < 0.0)
    if floor_sd is None:
        return "holds" if excludes_zero else "inconclusive"
    if abs(boot["diff"]) < k * floor_sd:
        return "ties"
    return "holds" if excludes_zero else "inconclusive"


def holm_adjust(p_values):
    """Holm-Bonferroni step-down adjusted p-values preserving input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adj = [0.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * float(p_values[idx]))
        prev = max(prev, val)
        adj[idx] = prev
    return adj


def eval_primary_contrasts(g71_u, s2_u, s4_u, n_boot=N_BOOT):
    """Evaluate all 12 registered primary contrasts and Holm-adjusted p-values for one sensor arm."""
    rows = []

    def add(cid, label, stack, die, metric, ga, gb, floor_sd, pred):
        boot = bootstrap_from_group_medians(ga, gb, n_boot=n_boot, seed=0)
        verdict = classify_contrast(boot, floor_sd)
        rows.append({
            "id": cid, "contrast": label, "stack": stack, "die": die, "metric": metric,
            **boot, "floor_sd": floor_sd,
            "bar_3x_floor": None if floor_sd is None else float(3.0 * floor_sd),
            "verdict": verdict, "predicted": pred,
        })

    for stack, u in (("g71", g71_u), ("s2", s2_u)):
        die = PRIMARY_DIE[stack]
        di = u["dies"].index(die)
        per, grp = u["per"], u["groups"]
        add(f"1a_{stack}", "ridge_map - field_model", stack, die, "peak_err_K",
            group_medians(per["ridge_map"]["peak_err_K"][:, di], grp),
            group_medians(per["field_model"]["peak_err_K"][:, di], grp),
            FLOOR_SD[("1a", stack)], "ties")
        add(f"1b_{stack}", "ridge_map - bayes_ref", stack, die, "pow_rel",
            group_medians(per["ridge_map"]["pow_rel"][:, di], grp),
            group_medians(per["bayes_ref"]["pow_rel"][:, di], grp),
            FLOOR_SD[("1b", stack)], "ties")
        add(f"2_{stack}", "mlp_3seed - ridge_map", stack, die, "peak_err_K",
            mlp3_group_medians(per, "peak_err_K", di, grp),
            group_medians(per["ridge_map"]["peak_err_K"][:, di], grp),
            FLOOR_SD[("2", stack)], "holds (>0)")

    di = s4_u["dies"].index("mid")
    per, grp = s4_u["per"], s4_u["groups"]
    g_nom = group_medians(per["nominal"]["peak_err_K"][:, di], grp)
    for cid, est in (("3a_matern", f"matern_l{MATERN_ELL:g}"), ("3a_tikh", "tikhonov_nominal"),
                     ("3a_bc", "bayes_carried"), ("3a_blw", "bayes_lw_carried")):
        add(cid, f"{est} - nominal", "s4", "mid", "peak_err_K",
            group_medians(per[est]["peak_err_K"][:, di], grp), g_nom, None, "holds (<0)")

    add("3b_peak", f"bayes_carried - matern_l{MATERN_ELL:g}", "s4", "mid", "peak_err_K",
        group_medians(per["bayes_carried"]["peak_err_K"][:, di], grp),
        group_medians(per[f"matern_l{MATERN_ELL:g}"]["peak_err_K"][:, di], grp), None, "inconclusive")
    add("3b_pow", f"bayes_carried - matern_l{MATERN_ELL:g}", "s4", "mid", "pow_rel",
        group_medians(per["bayes_carried"]["pow_rel"][:, di], grp),
        group_medians(per[f"matern_l{MATERN_ELL:g}"]["pow_rel"][:, di], grp), None, "holds (>0)")

    p_holm = holm_adjust([r["p"] for r in rows])
    for r, ph in zip(rows, p_holm):
        r["p_holm"] = ph
    return rows


def eval_sanity_controls(g71_u, s2_u, n_boot=N_BOOT):
    """Check sanity controls on ideal g71/s2: ridge_map_a10000 worse than ridge_map; field_model beats average."""
    out = {}
    for stack, u in (("g71", g71_u), ("s2", s2_u)):
        die = PRIMARY_DIE[stack]
        di = u["dies"].index(die)
        per, grp = u["per"], u["groups"]
        b_ctrl = bootstrap_from_group_medians(
            group_medians(per["ridge_map_a10000"]["peak_err_K"][:, di], grp),
            group_medians(per["ridge_map"]["peak_err_K"][:, di], grp),
            n_boot=n_boot, seed=0,
        )
        fsd = FLOOR_SD[("ctrl_ridge", stack)]
        ctrl_ok = b_ctrl["diff"] >= 3.0 * fsd and b_ctrl["ci95"][0] > 0.0
        b_fm = bootstrap_from_group_medians(
            group_medians(per["field_model"]["peak_err_K"][:, di], grp),
            group_medians(per["average"]["peak_err_K"][:, di], grp),
            n_boot=n_boot, seed=0,
        )
        fm_ok = b_fm["diff"] < 0.0 and b_fm["ci95"][1] < 0.0
        out[stack] = {
            "ridge_map_a10000_minus_ridge_map": {**b_ctrl, "floor_sd": fsd, "pass": ctrl_ok},
            "field_model_minus_average": {**b_fm, "pass": fm_ok},
        }
    return out


def _save_unit(unit_npz, per, groups, dies, extra):
    """Save one completed scoring unit atomically as npz + meta json."""
    unit_npz = Path(unit_npz)
    tmp_npz = unit_npz.with_suffix(".tmp.npz")
    arrays = {f"{e}/{k}": v for e, m in per.items() for k, v in m.items()}
    arrays["_groups"] = np.asarray(groups)
    arrays["_dies"] = np.asarray(dies)
    np.savez_compressed(tmp_npz, **arrays)
    os.replace(tmp_npz, unit_npz)
    _write_json_atomic(_sanitise_json(extra), unit_npz.with_suffix(".json"))


def _load_unit(unit_npz, est_names):
    """Load one cached unit's per-case metrics, groups, dies, and summary json."""
    unit_npz = Path(unit_npz)
    meta = json.loads(unit_npz.with_suffix(".json").read_text(encoding="utf-8"))
    per = {}
    with np.load(unit_npz, allow_pickle=False) as z:
        groups = z["_groups"]
        dies = [str(d) for d in z["_dies"]]
        for e in est_names:
            per[e] = {k: z[f"{e}/{k}"] for k in metrics.METRICS if f"{e}/{k}" in z}
            if f"{e}/peak_hat" in z:
                per[e]["peak_hat"] = z[f"{e}/peak_hat"]
    return {"meta": meta, "per": per, "groups": groups, "dies": dies}


def _mlp3_summary(per, dies, groups):
    """3-seed mean-of-group-medians summary dict for MLP across all dies."""
    return {
        "summary": {
            str(d): {
                "all": {
                    k: {
                        "mean_group_median": float(np.mean(list(gm.values()))) if (gm := mlp3_group_medians(per, k, di, groups)) else None,
                        "groups": len(np.unique(groups)),
                    }
                    for k in ("peak_err_K", "rmse_K", "pow_rel", "total_rel")
                }
            }
            for di, d in enumerate(dies)
        }
    }


def _score_seen(cs, names, split="test", return_fitted=False):
    """Fit each estimator on train and score `split`, returning summaries, per-case arrays, and optional fits."""
    tr, te = cs.idx("train"), cs.idx(split)
    if not len(tr) or not len(te):
        raise ValueError("need non-empty train and scored splits")
    pub = cs.public(te)
    groups, tags = cs.group[te], cs.tag[te]
    ests_out, per, fitted = {}, {}, {}
    for name in names:
        est = REGISTRY[name]()
        t0 = time.perf_counter()
        est.fit(cs, tr)
        t1 = time.perf_counter()
        pred = est.predict(pub)
        t2 = time.perf_counter()
        m = metrics.per_case(cs.T[te], pred["T"], float(cs.cell_um), cs.P[te] if cs.has_power else None, pred.get("P"))
        m["peak_hat"] = pred["T"].reshape(len(te), len(cs.dies), -1).max(-1)
        per[name] = m
        ests_out[name] = {
            "fit_s": round(t1 - t0, 3), "predict_s": round(t2 - t1, 3),
            "summary": score._summarise(m, cs.dies, groups, tags),
        }
        if return_fitted:
            fitted[name] = est
    if all(s in per for s in MLP_SEEDS):
        ests_out["mlp_3seed"] = _mlp3_summary(per, cs.dies, groups)
    coinc = None
    if "ridge_map" in per and "field_model" in per:
        diff_pk = np.median(np.abs(per["ridge_map"]["peak_hat"] - per["field_model"]["peak_hat"]), 0)
        coinc = {"median_abs_peak_diff_K_per_die": [float(x) for x in diff_pk]}
    meta = {
        "case_set": {
            "sha256": cs.sha256(), "stack_id": str(cs.stack_id), "n_train": len(tr), "n_scored": len(te),
            "split": split, "dies": [str(d) for d in cs.dies], "buried": [bool(b) for b in cs.buried],
            "sensors": len(cs.sensors), "noise_K": float(cs.noise_K),
        },
        "estimators": ests_out,
        "coincidence_ridge_field": coinc,
    }
    return (meta, per, groups, [str(d) for d in cs.dies], fitted) if return_fitted else (meta, per, groups, [str(d) for d in cs.dies])


def _score_cva6(cva6_cs, fitted, names):
    """Score cva6 (FF unseen-design) using estimators already fitted on g71 train."""
    idx = np.arange(cva6_cs.N)
    pub = cva6_cs.public(idx)
    groups, tags = cva6_cs.group[idx], cva6_cs.tag[idx]
    ests_out, per = {}, {}
    for name in names:
        t0 = time.perf_counter()
        pred = fitted[name].predict(pub)
        t1 = time.perf_counter()
        m = metrics.per_case(cva6_cs.T[idx], pred["T"], float(cva6_cs.cell_um), cva6_cs.P[idx], pred.get("P"))
        per[name] = m
        ests_out[name] = {"predict_s": round(t1 - t0, 3), "summary": score._summarise(m, cva6_cs.dies, groups, tags)}
    if all(s in per for s in MLP_SEEDS):
        ests_out["mlp_3seed"] = _mlp3_summary(per, cva6_cs.dies, groups)
    meta = {
        "case_set": {
            "sha256": cva6_cs.sha256(), "stack_id": str(cva6_cs.stack_id), "n_scored": cva6_cs.N,
            "corner": "FF", "tag": "unseen-design", "dies": [str(d) for d in cva6_cs.dies],
            "sensors": len(cva6_cs.sensors), "noise_K": float(cva6_cs.noise_K),
        },
        "estimators": ests_out,
    }
    return meta, per, groups, [str(d) for d in cva6_cs.dies]


def _score_s4(s4_cs, s2_cs):
    """Score zero-train S4 estimators using S2 train cases for carried priors (sealed=True)."""
    s2_tr = s2_cs.idx("train")
    ests = unseen.estimators_for("s4", s4_cs.dies, MATERN_ELL, "s2", s2_cs, s2_tr)
    idx = np.arange(s4_cs.N)
    t0 = time.perf_counter()
    summaries, per = unseen.score_zero_train(s4_cs, ests, idx, sealed=True)
    elapsed = round(time.perf_counter() - t0, 3)
    meta = {
        "case_set": {
            "sha256": s4_cs.sha256(), "stack_id": str(s4_cs.stack_id), "n_scored": s4_cs.N,
            "dies": [str(d) for d in s4_cs.dies], "buried": [bool(b) for b in s4_cs.buried],
            "sensors": len(s4_cs.sensors), "noise_K": float(s4_cs.noise_K),
        },
        "source_stack": "s2", "source_sha256": s2_cs.sha256(), "matern_ell": MATERN_ELL,
        "elapsed_s": elapsed,
        "estimators": {name: {"summary": s} for name, s in summaries.items()},
    }
    return meta, per, s4_cs.group[idx], [str(d) for d in s4_cs.dies], [e.name for e in ests]


def _check_pinned_shas():
    """Verify every pinned primary CaseSet SHA-256 on disk before scoring (A2)."""
    checked = {}
    for rel, want in PINNED_SHAS.items():
        cs = CaseSet.load(ROOT / rel)
        got = cs.sha256()
        if got != want:
            raise RuntimeError(f"SHA mismatch on {rel}: expected {want}, got {got}")
        checked[rel] = got
    return checked


def _run_or_load_seen(out_dir, unit_id, rel_path, names, need_fitted=False):
    """Run or resume one seen-stack scoring unit."""
    unit_npz = out_dir / f"{unit_id}.npz"
    if unit_npz.exists() and unit_npz.with_suffix(".json").exists() and not need_fitted:
        return _load_unit(unit_npz, names), None
    t0 = time.perf_counter()
    cs = CaseSet.load(ROOT / rel_path)
    out = _score_seen(cs, names, split="test", return_fitted=need_fitted)
    meta, per, grp, dies = out[:4]
    fitted = out[4] if need_fitted else None
    meta["source_path"] = rel_path
    _save_unit(unit_npz, per, grp, dies, meta)
    print(f"[{unit_id}] done in {time.perf_counter() - t0:.1f} s ({len(names)} ests)", flush=True)
    del cs
    gc.collect()
    return {"meta": meta, "per": per, "groups": grp, "dies": dies}, fitted


def _run_or_load_s4(out_dir, unit_id, rel_path, s2_cs):
    """Run or resume one S4 zero-train scoring unit."""
    s4_names = ("nominal", f"matern_l{MATERN_ELL:g}", "tikhonov_nominal", "bayes_carried", "bayes_lw_carried")
    unit_npz = out_dir / f"{unit_id}.npz"
    if unit_npz.exists() and unit_npz.with_suffix(".json").exists():
        return _load_unit(unit_npz, s4_names)
    t0 = time.perf_counter()
    cs = CaseSet.load(ROOT / rel_path)
    meta, per, grp, dies, _ = _score_s4(cs, s2_cs)
    meta["source_path"] = rel_path
    _save_unit(unit_npz, per, grp, dies, meta)
    print(f"[{unit_id}] done in {time.perf_counter() - t0:.1f} s (S4 zero-train)", flush=True)
    del cs
    gc.collect()
    return {"meta": meta, "per": per, "groups": grp, "dies": dies}


def main(out_arg=None):
    """Execute the single sealed G110 evaluation and write result.json + manifest.json."""
    t0 = time.perf_counter()
    out_dir = Path(out_arg or (ROOT / "gates/g110/runs/gated"))
    units_dir = out_dir / "units"
    units_dir.mkdir(parents=True, exist_ok=True)

    checked_shas = _check_pinned_shas()
    s2_ref = CaseSet.load(ROOT / "gates/g109/runs/gated/s2.npz")

    # 1. Primary ideal sets + cva6 (reusing g71 trained fits).
    cva6_npz = units_dir / "cva6.npz"
    need_g71_fits = not (cva6_npz.exists() and cva6_npz.with_suffix(".json").exists())
    g71_ideal, g71_fitted = _run_or_load_seen(units_dir, "g71_ideal", "gates/g109/runs/gated/g71.npz", FULL_ESTS, need_fitted=need_g71_fits)
    if need_g71_fits:
        cva6_cs = CaseSet.load(ROOT / "gates/g109/runs/amend/cva6.npz")
        cmeta, cper, cgrp, cdies = _score_cva6(cva6_cs, g71_fitted, FULL_ESTS)
        cmeta["source_path"] = "gates/g109/runs/amend/cva6.npz"
        _save_unit(cva6_npz, cper, cgrp, cdies, cmeta)
        cva6_u = {"meta": cmeta, "per": cper, "groups": cgrp, "dies": cdies}
        del cva6_cs, g71_fitted
        gc.collect()
        print("[cva6] scored from g71 fits", flush=True)
    else:
        cva6_u = _load_unit(cva6_npz, FULL_ESTS)

    s2_ideal, _ = _run_or_load_seen(units_dir, "s2_ideal", "gates/g109/runs/gated/s2.npz", FULL_ESTS)
    s4_ideal = _run_or_load_s4(units_dir, "s4_ideal", "gates/g109/runs/gated/s4.npz", s2_ref)

    # 2. Primary realistic sets (p_asap7_ring).
    g71_ring, _ = _run_or_load_seen(units_dir, "g71_p_asap7_ring", "gates/g109/runs/amend/g71_p_asap7_ring.npz", FULL_ESTS)
    s2_ring, _ = _run_or_load_seen(units_dir, "s2_p_asap7_ring", "gates/g109/runs/amend/s2_p_asap7_ring.npz", FULL_ESTS)
    s4_ring = _run_or_load_s4(units_dir, "s4_p_asap7_ring", "gates/g109/runs/amend/s4_p_asap7_ring.npz", s2_ref)

    # 3. D7 swapped-stack set.
    g71_swap, _ = _run_or_load_seen(units_dir, "g71_swapped", "gates/g109/runs/amend/g71_swapped.npz", FULL_ESTS)

    # 4. Remaining amended layout and circuit-profile variants (reported).
    sweep_meta = {}
    for stack, variants in SEEN_SWEEP.items():
        for v in variants:
            uid = f"{stack}_{v}"
            u, _ = _run_or_load_seen(units_dir, uid, f"gates/g109/runs/amend/{uid}.npz", SWEEP_ESTS)
            sweep_meta[uid] = u["meta"]
    for v in S4_SWEEP:
        uid = f"s4_{v}"
        u = _run_or_load_s4(units_dir, uid, f"gates/g109/runs/amend/{uid}.npz", s2_ref)
        sweep_meta[uid] = u["meta"]

    contrasts_ideal = eval_primary_contrasts(g71_ideal, s2_ideal, s4_ideal)
    contrasts_ring = eval_primary_contrasts(g71_ring, s2_ring, s4_ring)
    controls = eval_sanity_controls(g71_ideal, s2_ideal)
    controls_pass = all(
        controls[s]["ridge_map_a10000_minus_ridge_map"]["pass"] and controls[s]["field_model_minus_average"]["pass"]
        for s in ("g71", "s2")
    )

    tracked_files = [
        "gates/g110/run.py", "gates/g110/unseen.py", "opentsense/bench/learned.py",
        "opentsense/bench/estimators.py", "opentsense/bench/metrics.py", "opentsense/bench/score.py",
        *unseen.input_paths("g71"), *unseen.input_paths("s2"), *unseen.input_paths("s4"),
    ]
    result = _sanitise_json({
        "gate": "G110",
        "complete": True,
        "verdict": "PASS" if controls_pass else "FAIL",
        "pinned_case_set_shas": checked_shas,
        "sanity_controls": controls,
        "contrasts": {"ideal": contrasts_ideal, "p_asap7_ring": contrasts_ring},
        "primary": {
            "g71_ideal": g71_ideal["meta"], "s2_ideal": s2_ideal["meta"], "s4_ideal": s4_ideal["meta"],
            "g71_p_asap7_ring": g71_ring["meta"], "s2_p_asap7_ring": s2_ring["meta"], "s4_p_asap7_ring": s4_ring["meta"],
        },
        "extensions": {"cva6": cva6_u["meta"], "g71_swapped": g71_swap["meta"]},
        "variants": sweep_meta,
        "inputs_sha256": {p: manifest.file_sha256(str(ROOT / p)) for p in sorted(set(tracked_files))},
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_GB": round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e9, 3),
    })
    _write_json_atomic(result, out_dir / "result.json")
    _write_json_atomic({
        "gate": "G110", "script": "gates/g110/run.py", "verdict": result["verdict"],
        "complete": result["complete"], "pinned_case_set_shas": checked_shas,
        "inputs_sha256": result["inputs_sha256"],
        "wall_s": result["wall_s"], "peak_rss_GB": result["peak_rss_GB"],
    }, out_dir / "manifest.json")
    print(f"G110 {result['verdict']} in {result['wall_s']} s, peak_rss_GB={result['peak_rss_GB']}", flush=True)
    for arm in ("ideal", "p_asap7_ring"):
        print(f"--- {arm} ---")
        for r in result["contrasts"][arm]:
            print(f"  {r['id']:10s} {r['contrast']:32s} diff={r['diff']:+.4f} CI=[{r['ci95'][0]:+.4f},{r['ci95'][1]:+.4f}] "
                  f"p_holm={r['p_holm']:.4f} -> {r['verdict']} (pred: {r['predicted']})")
    return result


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
