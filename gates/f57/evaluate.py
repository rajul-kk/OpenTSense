"""Score F57 from <run>/scores.json and per_case.npz against registration.md; writes <run>/result.json.

Gated on the buried die `bot`, active kernels ihp_k0-k3 (80 cases), point values of the mean over kernels of each
kernel's median (G110's statistic); 95% group-bootstrap CIs (10,000, seed 0) reported, not gated:
  1a  |ridge_map - field_model| peak < 0.0311 K        1b  ridge_map - bayes_ref pow_rel <= -0.00167
  2   |mlp_3seed - ridge_map| peak < 0.1106 K          top-3 by peak among 8 named = {field_model, ridge_map, mlp_3seed}
  peak: field_model and ridge_map <= 0.30 K            power: ridge_map pow_rel <= 0.65 and < average's
Any failed validity check makes the result INCONCLUSIVE.

Usage (repo root): python gates/f57/evaluate.py <run dir>
"""
import json
import os
import sys
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f57.run import CVA6, G71, IHP, IHP_SHA, OWN  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402

ACTIVE = ("ihp_k0", "ihp_k1", "ihp_k2", "ihp_k3")
ALL = ACTIVE + ("ihp_k4",)
NAMED = ("average", "field_model", "bayes_power", "bayes_lw", "bayes_ref", "ridge_map", "ridge_map_a10000", "mlp_3seed")
TOP3 = {"field_model", "ridge_map", "mlp_3seed"}
BAR_1A, BAR_1B, BAR_2, CTRL_K = 0.0311, -0.00167, 0.1106, 0.0573   # registered (3 x G110's g71 floor SDs)
PEAK_K, POW_REL = 0.30, 0.65
PINNED_HERE = ("gates/f57/evaluate.py", "gates/f57/registration.md", "gates/g110/run.py")
N, D = 100, 2
COINC_K = 0.01


def metrics_used(name):
    return ("peak_err_K", "rmse_K") + (() if name == "field_model" else ("pow_rel", "total_rel"))


def load(run):
    d = json.load(open(os.path.join(run, "scores.json")))
    z = np.load(os.path.join(run, "per_case.npz"), allow_pickle=False)
    per = {}
    for k in z.files:
        if not k.startswith("_"):
            n, m = k.split("/")
            per.setdefault(n, {})[m] = z[k]
    return d, per, {k[1:]: z[k] for k in z.files if k.startswith("_")}


def gm(per, name, metric, di, groups, keep):
    """{kernel: median} over the kept kernels; mlp_3seed as G110 (mean of the seeds' kernel medians)."""
    if name == "mlp_3seed":
        sub = {s: {metric: per[s][metric][keep]} for s in g110.MLP_SEEDS}
        return g110.mlp3_group_medians(sub, metric, di, groups[keep])
    return g110.group_medians(per[name][metric][keep, di], groups[keep])


def contrasts(per, di, groups, kernels):
    keep = np.isin(groups, kernels)
    mean = lambda g: float(np.mean(list(g.values())))   # noqa: E731
    val = {(n, m): gm(per, n, m, di, groups, keep) for n in NAMED for m in ("peak_err_K", "pow_rel")
           if not (n == "field_model" and m == "pow_rel")}
    boot = lambda a, b, m: g110.bootstrap_from_group_medians(val[(a, m)], val[(b, m)])   # noqa: E731
    c = {"1a": boot("ridge_map", "field_model", "peak_err_K"), "1b": boot("ridge_map", "bayes_ref", "pow_rel"),
         "2": boot("mlp_3seed", "ridge_map", "peak_err_K"),
         "ctrl_ridge": boot("ridge_map_a10000", "ridge_map", "peak_err_K"),
         "ctrl_field": boot("field_model", "average", "peak_err_K")}
    peak = {n: mean(val[(n, "peak_err_K")]) for n in NAMED}
    pw = {n: mean(val[(n, "pow_rel")]) for n in NAMED if (n, "pow_rel") in val}
    return c, peak, pw, val


def checks(d, per, a, c, peak):
    groups = a["groups"]
    di = list(a["dies"]).index("bot")
    keep = np.isin(groups, ACTIVE)
    fin_T = all(np.all(np.isfinite(per[n][m])) for n in g110.FULL_ESTS for m in ("peak_err_K", "rmse_K"))
    fin_P = all(np.all(np.isfinite(per[n][m])) for n in g110.FULL_ESTS if n != "field_model"
                for m in ("pow_rel", "total_rel"))
    start, end = d["inputs_sha256_start"], d["inputs_sha256_end"]
    hats = [per[n]["peak_hat"] for n in ("ridge_map", "field_model")]
    coinc = float(np.median(np.abs(hats[0][keep, di] - hats[1][keep, di])))
    pnorm = d["min_true_power_norm_bot_active"]
    ok = {
        "shapes": (all(per[n][m].shape == (N, D) for n in g110.FULL_ESTS for m in metrics_used(n))
                   and all(h.shape == (N, D) for h in hats)
                   and all(a[k].shape == (N,) for k in ("groups", "split", "tag")) and a["dies"].shape == (D,)
                   and a["buried"].shape == (D,)),
        "evaluator_as_recorded": all(start.get(p) == manifest.file_sha256(os.path.join(ROOT, p)) for p in PINNED_HERE),
        "not_dry_check": d["dry_check"] is False and d["target"] == IHP,
        "inputs_unchanged": bool(start) and start == end and set(OWN) <= set(start) and None not in start.values(),
        "case_shas": d["case_sha256"] == {G71: g110.PINNED_SHAS[G71], CVA6: g110.PINNED_SHAS[CVA6], IHP: IHP_SHA},
        "fit_on_g71_train_only": d["n_train"] == 240,
        "cva6_parity": (set(d["cva6_parity_max_abs_diff"]) == set(g110.FULL_ESTS) | {"mlp_3seed"}
                        and all(v == 0.0 for v in d["cva6_parity_max_abs_diff"].values())),
        "schema": (len(groups) == N and sorted(set(groups)) == list(ALL)
                   and all(int((groups == k).sum()) == 20 for k in ALL) and set(a["split"]) == {"test"}
                   and set(a["tag"]) == {"unseen-design-ihp"} and list(a["dies"]) == ["top", "bot"]
                   and bool(a["buried"][di]) and d["noise_K"] == 0.1 and d["sensors_equal_g71"]),
        "all_estimators": set(g110.FULL_ESTS) <= set(per),
        "finite_temperature_metrics": fin_T, "finite_power_metrics": fin_P,
        "ctrl_ridge": c["ctrl_ridge"]["diff"] >= CTRL_K and c["ctrl_ridge"]["ci95"][0] > 0,
        "ctrl_field": c["ctrl_field"]["diff"] < 0 and c["ctrl_field"]["ci95"][1] < 0,
        "not_coincident": bool(np.all(np.isfinite(hats))) and coinc > COINC_K,
        "power_norm_above_clamp": isinstance(pnorm, float) and np.isfinite(pnorm) and pnorm > 1e-30,
    }
    return {k: bool(v) for k, v in ok.items()}, coinc


def main(run):
    if os.path.exists(os.path.join(run, "result.json")):
        raise SystemExit(f"{run}/result.json exists")
    try:
        d, per, a = load(run)
        di = list(a["dies"]).index("bot")
        c, peak, pw, _ = contrasts(per, di, a["groups"], ACTIVE)
        ok, coinc = checks(d, per, a, c, peak)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, zipfile.BadZipFile, EOFError) as e:
        ok = {"record_readable": False, "error": repr(e)}
    if not all(v is True for v in ok.values()):
        out = {"verdict": "INCONCLUSIVE", "valid": False, "checks": ok}
        g110._write_json_atomic(g110._sanitise_json(out), os.path.join(run, "result.json"))
        print("INCONCLUSIVE", {k: v for k, v in ok.items() if v is not True})
        return
    order = sorted(NAMED, key=lambda n: peak[n])
    top3 = set(order[:3]) if peak[order[2]] < peak[order[3]] else set()   # a tie at third place fails
    parts = {
        "1a |ridge_map - field_model| peak < 0.0311 K": (c["1a"]["diff"], abs(c["1a"]["diff"]) < BAR_1A),
        "1b ridge_map - bayes_ref pow_rel <= -0.00167": (c["1b"]["diff"], c["1b"]["diff"] <= BAR_1B),
        "2 |mlp_3seed - ridge_map| peak < 0.1106 K": (c["2"]["diff"], abs(c["2"]["diff"]) < BAR_2),
        "top-3 by peak = {field_model, ridge_map, mlp_3seed}": (sorted(top3), top3 == TOP3),
        "field_model peak <= 0.30 K": (peak["field_model"], peak["field_model"] <= PEAK_K),
        "ridge_map peak <= 0.30 K": (peak["ridge_map"], peak["ridge_map"] <= PEAK_K),
        "ridge_map pow_rel <= 0.65": (pw["ridge_map"], pw["ridge_map"] <= POW_REL),
        "ridge_map pow_rel < average's": (pw["ridge_map"] - pw["average"], pw["ridge_map"] < pw["average"]),
    }
    verdict = "PASS" if all(v[1] for v in parts.values()) else "FAIL"
    rc, rp, rw, _ = contrasts(per, di, a["groups"], ALL)
    k4 = ~np.isin(a["groups"], ACTIVE)
    rep = {"all_five": {"contrasts": rc, "peak_err_K": rp, "pow_rel": rw},
           "k4_alone_median": {n: {m: float(np.mean(list(gm(per, n, m, di, a["groups"], k4).values())))
                                   for m in ("peak_err_K", "pow_rel") if not (n == "field_model" and m == "pow_rel")}
                               for n in NAMED}}
    out = {"verdict": verdict, "valid": True, "checks": ok, "non_coincidence_K": coinc,
           "parts": {k: {"value": v, "ok": o} for k, (v, o) in parts.items()},
           "active": {"contrasts": c, "peak_err_K": peak, "pow_rel": pw,
                      "g110_style_verdicts": {k: g110.classify_contrast(c[k], g110.FLOOR_SD[(k, "g71")])
                                              for k in ("1a", "1b", "2")}},
           "reported": rep}
    g110._write_json_atomic(g110._sanitise_json(out), os.path.join(run, "result.json"))
    print(verdict, {k: v for k, v in parts.items()})


if __name__ == "__main__":
    main(sys.argv[1])
