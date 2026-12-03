"""F44 (G85) sealed run: per bond tier, fit the G110 core estimators on train and score the test split once.

    python gates/f44/run.py OUT_DIR

Bars, pins and the verdict rule are in `registration.md`; the thresholds below are its single source (A9). One unit
= one tier's test scores (`<tier>_test.npz`), pinned to the case sha that made it (A17); `result.json` is rewritten
atomically at the end with `complete` computed from the units and an end marker the evaluator requires.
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
from gates.f44.capture_bond import BOND_UM, TIERS
from gates.f44.dry_floor import (
    BASE,
    NAMES,
    boot_ci,
    dfs_per_die,
    group_vec,
    load_paired,
)
from gates.f44.dry_nobur import nobur_child
from opentsense import manifest
from opentsense.bench import metrics
from opentsense.bench.learned import REGISTRY

DIE = "bot"                                    # the buried die
PRIMARY = ("bayes_ref", "ridge_map")
THICK = tuple(t for t in TIERS if TIERS[t][1] == BOND_UM)
THIN = {"r1p2": "r1p2_thin", "r0p3": "r0p3_thin"}
TOP = "r0p3"
K_FLOOR = 3.0
TREND_MAX = -0.8                               # Spearman of buried pow_rel against R'' over the thick tiers
C2_NOBUR_MIN_K = 0.30                          # owner decision 1 (24 Nov)
C2_WITH_MAX_K = 0.25
FIELDS = metrics.METRICS + ("peak_hat",)
DRY = HERE / "record" / "2026-11-24_dry_v1" / "summary.json"
DRY_SHA = "634d5496c90d21357b8d04d9c6ddd317c4cb5665221180409e890a04a992d325"
DRY_THIN = HERE / "record" / "2026-11-25_dry_v2" / "summary.json"     # thick - thin floors (owner decision 2)
DRY_THIN_SHA = "b2efe54bbadee499bdb1b19ba5b5083955fe31e069bb2f2516230ecb15d3dc91"   # registration.md section 2
PINNED = {                                     # tier or "r13_nobur8" -> CaseSet sha256 (registration.md section 2)
    "r13": "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f",
    "r10": "2c8e9efa543360cfe8c741d090793264c20115fda24b7985c5a953025ec61ba9",
    "r5": "87cf634e6a86fea8a0df7d313e6f6a2a3e2a9f1e4eecb4a9675c62d6381191e6",
    "r2p5": "83bc9dbb195330a0c455c606a65d7eec34d353ac97c7898a14d7b133d84580d8",
    "r1p2": "1c887b7331f50dcd2388c582ac4a7d1048882367b2e205295763d9ba4b88d88d",
    "r0p3": "3a3b3b564f64721e20e8a567bc8fc043eef577e702514116ca253d4debb2efc0",
    "r1p2_thin": "d2e60197eab16ab610e99c12b2be61bbbaa64996326331e4e943418db0f29834",
    "r0p3_thin": "24d9bba2938820723e86efc58dd7c88f6273314a4d9256408e10328adc7e1b7d",
    "r13_nobur8": "d15375556e5a7bf1899d25bd129455adca9ff95b13a690b50fa2df0e5b8c8495",
}


def test_unit(cs, f):
    """Test-split metrics of each estimator fitted on train; cached in `f` with the case sha that made them."""
    sha = cs.sha256()
    if not f.exists():
        t0 = time.perf_counter()
        tr, te = cs.idx("train"), cs.idx("test")
        per = {}
        for n in NAMES:
            p = REGISTRY[n]().fit(cs, tr).predict(cs.public(te))
            m = metrics.per_case(cs.T[te], p["T"], float(cs.cell_um), cs.P[te], p.get("P"))
            m["peak_hat"] = p["T"].reshape(len(te), len(cs.dies), -1).max(-1)
            per[n] = m
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, case_sha256=sha, **{f"{n}/{k}": v for n, m in per.items() for k, v in m.items()})
        os.replace(tmp, f)
        print(f"{f.stem}: {time.perf_counter() - t0:.0f} s", flush=True)
    with np.load(f) as z:
        if "case_sha256" not in z or str(z["case_sha256"]) != sha:
            raise ValueError(f"{f}: cached unit is not pinned to case set {sha[:12]}; use a new OUT_DIR")
        return {n: {k: z[f"{n}/{k}"] for k in FIELDS if f"{n}/{k}" in z} for n in NAMES}


def contrast(ua, ub, n, k, i, groups):
    """Paired a - b over test groups: mean of per-group median differences and its group-bootstrap 95% CI."""
    d = group_vec(ua, n, k, i, groups) - group_vec(ub, n, k, i, groups)
    return {"diff": float(d.mean()), "ci95": boot_ci(d), "groups": len(d)}


def evaluate(units, nobur, groups, i, floors):
    """Every bar of registration.md section 4 from the test units; no I/O. Any non-finite per-case input on the
    buried die (primary power errors, the control's peak errors) stops here with finite = False (L94)."""
    inputs = [u[n]["pow_rel"][:, i] for u in units.values() for n in PRIMARY] + \
        [u["ridge_map"]["peak_err_K"][:, i] for u in (units[BASE], nobur)]
    if not (all(np.isfinite(v).all() for v in inputs) and np.isfinite(list(floors.values())).all()):
        return {"finite": False, "bars": {"primary": False, "trend": False, "control2": False}}
    score = {t: {n: float(group_vec(u, n, "pow_rel", i, groups).mean()) for n in PRIMARY} for t, u in units.items()}
    primary = {}
    for n in PRIMARY:
        c = contrast(units[TOP], units[BASE], n, "pow_rel", i, groups)
        thr = K_FLOOR * floors[f"{TOP}-{BASE}/{n}"]
        c.update(threshold=thr, holds=bool(c["ci95"][0] > 0 and c["diff"] >= thr))
        primary[n] = c
    r = [TIERS[t][0] for t in THICK]
    trend = {n: float(spearmanr(r, [score[t][n] for t in THICK])[0]) if np.ptp([score[t][n] for t in THICK]) > 0
             else float("nan") for n in PRIMARY}   # constant series: no trend (L97), so the bar cannot hold
    with_k = float(group_vec(units[BASE], "ridge_map", "peak_err_K", i, groups).mean())
    nobur_k = float(group_vec(nobur, "ridge_map", "peak_err_K", i, groups).mean())
    thin = {}
    for thick, tn in THIN.items():
        for n in PRIMARY:
            c = contrast(units[thick], units[tn], n, "pow_rel", i, groups)
            c["threshold"] = K_FLOOR * floors[f"{thick}-{tn}/{n}"]
            c["confound"] = bool(abs(c["diff"]) > c["threshold"])
            thin[f"{thick}-{tn}/{n}"] = c
    bars = {"primary": all(p["holds"] for p in primary.values()),
            "trend": all(np.isfinite(v) and v <= TREND_MAX for v in trend.values()),
            "control2": bool(nobur_k > C2_NOBUR_MIN_K and with_k < C2_WITH_MAX_K)}
    return {"score_pow_rel": score, "primary": primary, "trend_spearman_vs_R": trend,
            "control2": {"ridge_map_peak_K_with_buried": with_k, "ridge_map_peak_K_nobur8": nobur_k,
                         "nobur_min_K": C2_NOBUR_MIN_K, "with_max_K": C2_WITH_MAX_K},
            "thin": thin, "bars": bars, "finite": True}


def json_safe(x):
    """Non-finite floats become None so the record can be written with allow_nan=False (L9, L94)."""
    if isinstance(x, dict):
        return {k: json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_safe(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return float(x) if np.isfinite(x) else None
    return x


def verdict(res, complete):
    if not complete or not res["finite"]:
        return "INCONCLUSIVE"
    if not res["bars"]["control2"]:
        return "INCONCLUSIVE"      # the control could not show the peak bar can fail
    return "PASS" if res["bars"]["primary"] and res["bars"]["trend"] else "FAIL"


def load_pinned(path, sha):
    if manifest.file_sha256(str(path)) != sha:
        raise ValueError(f"{path} does not match its pinned sha256")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def floors_from(tiers, pairs):
    """Floor SDs keyed by contrast (`r0p3-r13/<est>`, `<thick>-<thin>/<est>`): the primary from the v1 record's
    `tiers`, each thin pair from the v2 record's `thin_pairs`."""
    key = lambda n: f"{n}/{DIE}/pow_rel"
    return {**{f"{TOP}-{BASE}/{n}": tiers[TOP]["vs_base"][key(n)]["floor_sd"] for n in PRIMARY},
            **{f"{t}-{tn}/{n}": pairs[f"{t}-{tn}"][key(n)]["floor_sd"] for t, tn in THIN.items() for n in PRIMARY}}


def dry_floors():
    return floors_from(load_pinned(DRY, DRY_SHA)["tiers"], load_pinned(DRY_THIN, DRY_THIN_SHA)["thin_pairs"])


def reported_scores(units, groups, dies):
    """Every estimator's mean-over-programs score per unit, die and metric (reported, not gated; secondary
    G110 ranking). `field_model` predicts no power, so it has no `pow_rel`."""
    return {t: {f"{n}/{d}/{k}": float(group_vec(u, n, k, i, groups).mean())
                for i, d in enumerate(dies) for n in NAMES for k in ("peak_err_K", "pow_rel")
                if not (n == "field_model" and k == "pow_rel")} for t, u in units.items()}


def check_pins(cases):
    bad = {k: cs.sha256() for k, cs in cases.items() if PINNED.get(k) != cs.sha256()}
    if bad or set(PINNED) != set(cases):
        raise ValueError(f"case sets differ from registration.md pins: {sorted(bad)} / {sorted(set(PINNED) ^ set(cases))}")


def main(out):
    out = Path(out)
    if (out / "result.json").exists():
        raise SystemExit(f"{out / 'result.json'} exists: the sealed run is single-pass (A14)")
    out.mkdir(parents=True, exist_ok=True)
    floors = dry_floors()
    cases = load_paired(list(TIERS))
    cases["r13_nobur8"] = nobur_child(BASE, cases[BASE])
    check_pins(cases)
    b = cases[BASE]
    te = b.idx("test")
    groups, i = b.group[te], list(b.dies).index(DIE)
    for t, cs in cases.items():
        if not (np.array_equal(cs.group[cs.idx("test")], groups) and np.array_equal(cs.P[cs.idx("test")], b.P[te])):
            raise ValueError(f"{t}: test cases differ from {BASE} beyond the operator")
    units = {t: test_unit(cs, out / f"{t}_test.npz") for t, cs in cases.items()}
    res = evaluate({t: u for t, u in units.items() if t != "r13_nobur8"}, units["r13_nobur8"], groups, i, floors)
    complete = sorted(units) == sorted(PINNED)
    res.update(verdict=verdict(res, complete), complete=complete, die=DIE, test_groups=len(np.unique(groups)),
               case_set_sha256={k: cs.sha256() for k, cs in cases.items()}, dry_summary_sha256=DRY_SHA,
               dry_thin_summary_sha256=DRY_THIN_SHA, floors=floors,
               reported_scores=reported_scores(units, groups, list(b.dies)),
               dfs_reported={t: dfs_per_die(cs) for t, cs in cases.items() if t in TIERS},
               end_marker="f44-run-complete")
    tmp = out / "result.json.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(json_safe(res), fh, indent=1, allow_nan=False)
    os.replace(tmp, out / "result.json")
    print("verdict", res["verdict"], "->", out / "result.json", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
