"""Score F54 from <run>/scores.json and <run>/units/*.npz against registration.md; writes <run>/result.json.

Gated arm `instance`, G71 `bot`, test split, G110's statistic (mean over the 4 test groups of each group's median;
`mlp_3seed` the mean of the seeds' group medians) and paired group bootstrap (10,000, seed 0):
  1a       |ridge_map - field_model| peak < 0.0311 K
  1b       ridge_map - bayes_ref pow_rel <= +0.00167
  ranking  field_model - average, field_model - bayes_ref, ridge_map - bayes_ref peak < 0, CI upper < 0
  peak     field_model <= 0.132 K, ridge_map <= 0.143 K
Any failed validity check (common, or of the instance arm) makes the result INCONCLUSIVE; `uniform` is reported with
its own validity.

Usage (repo root): python gates/f54/evaluate.py <run dir>
"""
import json
import os
import sys
import zipfile
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f54.run import ARMS, G109_SHA, REC, own
from gates.g110 import run as g110
from opentsense import manifest

BAR_1A, BAR_1B, PEAK = 0.0311, 0.00167, {"field_model": 0.132, "ridge_map": 0.143}
FLOOR_1B, CTRL = 0.00167, 0.057276                              # registered literals (1b classes, ridge control)
ALL = (*g110.FULL_ESTS, "mlp_3seed")
PINNED_HERE = ("gates/f54/evaluate.py", "gates/f54/registration.md", "gates/g110/run.py", REC)
N_TRAIN, N_SCORED, N_GROUPS, N_WINDOWS, N_IDLE, N_CASES = 240, 80, 4, 419, 39, 400
TOL_COVER, TOL_RECON, TOL_CONS, TOL_DIRECT, TOL_NOISE, TOL_G110 = 1e-5, 1e-7, 1e-10, 1e-4, 1e-5, 1e-6
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, zipfile.BadZipFile, EOFError, zlib.error,
          OverflowError, ZeroDivisionError)


def num(x):
    """float(x), or NaN for None and anything non-numeric (every comparison with NaN fails)."""
    try:
        return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else float("nan")
    except OverflowError:
        return float("nan")


def metrics_used(name):
    return ("peak_err_K", "rmse_K") + (() if name == "field_model" else ("pow_rel", "total_rel"))


def gm(u, name, metric, di):
    if name == "mlp_3seed":
        return g110.mlp3_group_medians(u["per"], metric, di, u["groups"])
    return g110.group_medians(u["per"][name][metric][:, di], u["groups"])


def analyse(u):
    """Contrasts, peaks and controls of one scored unit on `bot`."""
    di = u["dies"].index("bot")
    boot = lambda a, b, m: g110.bootstrap_from_group_medians(gm(u, a, m, di), gm(u, b, m, di))
    c = {"1a": boot("ridge_map", "field_model", "peak_err_K"), "1b": boot("ridge_map", "bayes_ref", "pow_rel"),
         "2": boot("mlp_3seed", "ridge_map", "peak_err_K"),
         "field_vs_average": boot("field_model", "average", "peak_err_K"),
         "field_vs_bayes_ref": boot("field_model", "bayes_ref", "peak_err_K"),
         "ridge_vs_bayes_ref": boot("ridge_map", "bayes_ref", "peak_err_K"),
         "ctrl_ridge": boot("ridge_map_a10000", "ridge_map", "peak_err_K")}
    peak = {n: float(np.mean(list(gm(u, n, "peak_err_K", di).values()))) for n in ALL}
    for k in ("1a", "1b", "2"):
        c[k]["g110_style_verdict"] = g110.classify_contrast(c[k], g110.FLOOR_SD[(k, "g71")])
    d, lo, hi = c["1b"]["diff"], *c["1b"]["ci95"]
    c["1b"]["reviewer2_class"] = ("retained" if d <= -FLOOR_1B and hi < 0 else "reversal" if d >= FLOOR_1B and lo > 0
                                  else "tie" if abs(d) < FLOOR_1B else "unclear")
    ph = [u["per"][n].get("peak_hat") for n in ("ridge_map", "field_model")]
    good = all(isinstance(x, np.ndarray) and x.shape == (N_SCORED, len(u["dies"])) and np.isfinite(x).all() for x in ph)
    distinct = float(np.abs(ph[0][:, di] - ph[1][:, di]).max()) if good else float("nan")
    return {"contrasts": c, "peak_err_K": peak, "ridge_field_peak_hat_max_abs_diff_K": distinct}


def unit_ok(u, sc, sha, groups):
    """Shapes, counts, metadata, the unit's case-set sha256 and its exact test-group order."""
    nd = len(u["dies"])
    m = u["meta"]["case_set"]
    return (len(u["groups"]) == N_SCORED and len(set(u["groups"])) == N_GROUPS
            and set(g110.FULL_ESTS) <= set(u["per"])
            and all(u["per"][n][k].shape == (N_SCORED, nd) for n in g110.FULL_ESTS for k in metrics_used(n))
            and m == sc and m["split"] == "test" and m["n_train"] == N_TRAIN and m["n_scored"] == N_SCORED
            and m["dies"] == u["dies"] and m["sha256"] == sha and np.array_equal(u["groups"], groups))


def arm_checks(s, units, an, arm):
    """Validity of one floorplan arm; any unreadable value fails its own check only."""
    try:
        b, u, sc, a = s["builds"][arm], units[arm], s["scored"][arm], an[arm]
        c = a["contrasts"]
        fin = all(np.all(np.isfinite(u["per"][n][k])) for n in g110.FULL_ESTS for k in metrics_used(n))
        ok = {"conservation": 0 <= num(b["conservation_max_W"]) <= TOL_CONS,
              "cores_inside_block": b["cores_inside_block"] is True,
              "dP_zero_outside_block": b["dP_zero_outside_block"] is True,
              "non_power_arrays_preserved": b["non_power_arrays_differing"] == [],
              "top_bins_equal": b["top_bins_equal"] is True,
              "direct_solve": 0 <= num(b["direct_solve_max_K"]) <= TOL_DIRECT,
              "noise_residual": 0 <= num(b["noise_residual_max_K"]) <= TOL_NOISE,
              "unit_shapes_counts_meta": unit_ok(u, sc, b["sha256"], units["g109"]["groups"]), "finite_per_case": bool(fin),
              "ci_finite": all(np.all(np.isfinite([num(c[k]["diff"]), *map(num, c[k]["ci95"])])) for k in c),
              "predictions_distinct": num(a["ridge_field_peak_hat_max_abs_diff_K"]) > 0,
              "ctrl_ridge": num(c["ctrl_ridge"]["diff"]) >= CTRL and num(c["ctrl_ridge"]["ci95"][0]) > 0}
    except ERRORS as e:
        ok = {"readable": False, "error": repr(e)}
    return {k: v if k == "error" else bool(v) for k, v in ok.items()}


def common_checks(s, units):
    start, end = s["inputs_sha256_start"], s["inputs_sha256_end"]
    p, g = s["parse"], s["g109"]
    want = {*g110.FULL_ESTS, "mlp_3seed"}
    diffs = s["g109_vs_g110_max_abs_diff"]
    ok = {"evaluator_and_reference_as_recorded": all(start.get(q) == manifest.file_sha256(os.path.join(ROOT, q))
                                                     for q in PINNED_HERE),
          "not_dry_check": s["dry_check"] is False and s["split"] == "test",
          "inputs_unchanged": (bool(start) and start == end and None not in start.values()
                               and {q for q in own() if "/power/w" not in q} <= set(start)
                               and sum("/power/w" in q for q in start) == N_WINDOWS),
          "g84_inputs_recorded": bool(s["g84_inputs_sha256"]) and any(q.endswith("timeline.csv") for q in s["g84_inputs_sha256"]),
          "parse": (p["windows"] == N_WINDOWS and p["idle_windows"] == N_IDLE and p["programs"] == 20
                    and 0 <= num(p["max_abs_cover_minus_1"]) <= TOL_COVER and p["bins_nonnegative"] is True),
          "g109_registered": g["sha256"] == G109_SHA and g["is_registered"] is True,
          "g109_rebuild_parity": g["rebuild_sha256"] == G109_SHA and g["rebuild_parity"] is True and g["cases"] == N_CASES,
          "stretched_reconstruction": (0 <= num(g["stretched_vs_rebuild_max_W"]) <= TOL_RECON
                                       and 0 <= num(g["stretched_bins_vs_stored_max_W"]) <= TOL_RECON),
          "arm_block_totals_equal": 0 <= num(s["arm_block_total_max_diff_W"]) <= TOL_CONS,
          "g109_reproduces_g110": set(diffs) == want and all(0.0 <= num(v) <= TOL_G110 for v in diffs.values()),
          "g109_shapes_counts_meta": unit_ok(units["g109"], s["scored"]["g109"], G109_SHA, units["g109"]["groups"])}
    return {k: bool(v) for k, v in ok.items()}


def parts(a):
    c, peak = a["contrasts"], a["peak_err_K"]
    r = {"1a": (c["1a"]["diff"], abs(c["1a"]["diff"]) < BAR_1A), "1b": (c["1b"]["diff"], c["1b"]["diff"] <= BAR_1B)}
    for k in ("field_vs_average", "field_vs_bayes_ref", "ridge_vs_bayes_ref"):
        r[f"ranking {k}"] = (c[k]["diff"], c[k]["diff"] < 0 and c[k]["ci95"][1] < 0)
    for n, bar in PEAK.items():
        r[f"{n} peak <= {bar}"] = (peak[n], peak[n] <= bar)
    return r


def main(run):
    if os.path.exists(os.path.join(run, "result.json")):
        raise SystemExit(f"{run}/result.json exists")
    report, gated, uniform_ok = {}, {}, {}
    try:
        s = json.load(open(os.path.join(run, "scores.json")))
        units = {k: g110._load_unit(os.path.join(run, "units", f"g71_{k}.npz"), g110.FULL_ESTS) for k in (*ARMS, "g109")}
        an = {k: analyse(u) for k, u in units.items()}
        ok = common_checks(s, units)
        ok.update({f"instance/{k}": v for k, v in arm_checks(s, units, an, "instance").items()})
        uniform_ok = arm_checks(s, units, an, "uniform")
        rec = json.load(open(os.path.join(ROOT, REC)))["primary"]["g71_ideal"]["estimators"]
        g110_peak = {n: rec[n]["summary"]["bot"]["all"]["peak_err_K"]["mean_group_median"] for n in ALL}
        report["g109"] = an["g109"]
        for arm in ARMS:
            p = parts(an[arm])
            report[arm] = {**an[arm], "parts": {k: {"value": v, "ok": o} for k, (v, o) in p.items()},
                           "peak_ratio_to_g110": {n: an[arm]["peak_err_K"][n] / g110_peak[n] if g110_peak[n] else None for n in ALL}}
            if arm == "instance":
                gated = p
        report["instance_minus_uniform_peak_K"] = {n: an["instance"]["peak_err_K"][n] - an["uniform"]["peak_err_K"][n]
                                                   for n in ALL}
    except ERRORS as e:
        ok = {"record_readable": False, "error": repr(e)}
    valid = all(v is True for k, v in ok.items() if k != "error") and "error" not in ok
    uniform_valid = (bool(uniform_ok) and all(v is True for k, v in uniform_ok.items() if k != "error")
                     and all(v is True for k, v in ok.items() if not k.startswith("instance/") and k != "error")
                     and "error" not in ok)
    verdict = ("PASS" if all(o for _, o in gated.values()) else "FAIL") if valid else "INCONCLUSIVE"
    out = {"verdict": verdict, "valid": valid, "checks": ok, "uniform_checks": uniform_ok, "uniform_valid": uniform_valid,
           "parts": {k: {"value": v, "ok": o} for k, (v, o) in gated.items()}, "reported": report}
    g110._write_json_atomic(g110._sanitise_json(out), os.path.join(run, "result.json"))
    print(verdict, {k: v for k, v in ok.items() if v is not True} if not valid else gated, "uniform valid", uniform_valid)


if __name__ == "__main__":
    main(sys.argv[1])
