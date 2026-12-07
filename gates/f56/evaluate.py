"""Score F56 from <run>/scores.json and <run>/units/*.npz against registration.md; writes <run>/result.json.

Gated arm `regional` on both stacks' logic die (g71 `bot`, s2 `base`), test split, G110's statistic (mean over the 4
test groups of each group's median; `mlp_3seed` the mean of the seeds' group medians) and paired group bootstrap
(10,000, seed 0):
  1a  |ridge_map - field_model| peak < 0.0311 K (g71), < 0.0623 K (s2)
  1b  ridge_map - bayes_ref pow_rel <= -0.00167 (g71), <= -0.00145 (s2), CI upper < 0
  peak  min(field_model, ridge_map) <= 1.35 x G110's recorded value; best of the panel <= G110's best + 0.050 K (g71),
        + 0.150 K (s2)
Any failed validity check (common, or of the regional arm) makes the result INCONCLUSIVE; `total` is reported with
its own validity.

Usage (repo root): python gates/f56/evaluate.py <run dir>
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
from gates.f56.dry import glitch  # noqa: E402
from gates.f56.run import REC, STACKS, own  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402

BAR_1A = {"g71": 0.0311, "s2": 0.0623}
BAR_1B = {"g71": -0.00167, "s2": -0.00145}
PEAK_REL = 1.35
PANEL_ADD = {"g71": 0.050, "s2": 0.150}
PANEL = ("average", "field_model", "bayes_power", "bayes_lw", "bayes_ref", "ridge_map", "mlp_3seed")
PINNED_HERE = ("gates/f56/evaluate.py", "gates/f56/registration.md", "gates/g110/run.py", REC)
N_TRAIN, N_SCORED, N_GROUPS = 240, 80, 4
CPU_RATIO, W1_RATIO = 1.172, 1.236                  # registered centres of the 1% bands
TOL_RATIO, TOL_FRONT, PLUMB_K, CORR = 0.01, 1e-6, 0.01, 0.9999
ARMS = ("front", "total", "regional")
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, zipfile.BadZipFile, EOFError, zlib.error)


def num(x):
    """float(x), or NaN for None and anything non-numeric (every comparison with NaN fails)."""
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else float("nan")


def metrics_used(name):
    return ("peak_err_K", "rmse_K") + (() if name == "field_model" else ("pow_rel", "total_rel"))


def gm(u, name, metric, di):
    if name == "mlp_3seed":
        return g110.mlp3_group_medians(u["per"], metric, di, u["groups"])
    return g110.group_medians(u["per"][name][metric][:, di], u["groups"])


def analyse(u, stack):
    """Contrasts, peaks and sanity controls of one scored unit on the stack's logic die."""
    di = u["dies"].index(g110.PRIMARY_DIE[stack])
    boot = lambda a, b, m: g110.bootstrap_from_group_medians(gm(u, a, m, di), gm(u, b, m, di))   # noqa: E731
    c = {"1a": boot("ridge_map", "field_model", "peak_err_K"), "1b": boot("ridge_map", "bayes_ref", "pow_rel"),
         "2": boot("mlp_3seed", "ridge_map", "peak_err_K"),
         "ctrl_ridge": boot("ridge_map_a10000", "ridge_map", "peak_err_K"),
         "ctrl_field": boot("field_model", "average", "peak_err_K")}
    peak = {n: float(np.mean(list(gm(u, n, "peak_err_K", di).values()))) for n in PANEL + ("ridge_map_a10000",)}
    for k in ("1a", "1b", "2"):
        c[k]["g110_style_verdict"] = g110.classify_contrast(c[k], g110.FLOOR_SD[(k, stack)])
    return {"contrasts": c, "peak_err_K": peak}


def unit_ok(u, sc):
    """Shapes, counts and metadata of one scored unit (scores.json's entry `sc`, the unit's own meta)."""
    nd = len(u["dies"])
    m = u["meta"]["case_set"]
    return (len(u["groups"]) == N_SCORED and len(set(u["groups"])) == N_GROUPS
            and set(g110.FULL_ESTS) <= set(u["per"])
            and all(u["per"][n][k].shape == (N_SCORED, nd) for n in g110.FULL_ESTS for k in metrics_used(n))
            and m == sc and m["split"] == "test" and m["n_train"] == N_TRAIN and m["n_scored"] == N_SCORED
            and m["dies"] == u["dies"])


def arm_checks(s, units, an, stack, arm):
    """Validity of one glitch arm on one stack; any unreadable value fails its own check only."""
    try:
        b, u, sc = s["builds"][f"{stack}/{arm}"], units[(stack, arm)], s["scored"][f"{stack}/{arm}"]
        c = an[(stack, arm)]["contrasts"]
        fin = all(np.all(np.isfinite(u["per"][n][k])) for n in g110.FULL_ESTS for k in metrics_used(n))
        ctrl = 3.0 * g110.FLOOR_SD[("ctrl_ridge", stack)]
        ok = {"plumbing": num(b["plumbing_max_dT_K"]) < PLUMB_K, "tpu_block_w_restored": b["tpu_block_w_restored"] is True,
              "non_power_arrays_preserved": b["non_power_arrays_differing"] == [],
              "P_nonnegative": b["P_nonnegative"] is True,
              "cpu_block_ratio": abs(num(b["cpu_block_ratio"]) / CPU_RATIO - 1) <= TOL_RATIO,
              "unit_shapes_counts_meta": unit_ok(u, sc), "finite_per_case": bool(fin),
              "ci_finite": all(np.all(np.isfinite([num(c[k]["diff"]), *map(num, c[k]["ci95"])])) for k in c),
              "ctrl_ridge": num(c["ctrl_ridge"]["diff"]) >= ctrl and num(c["ctrl_ridge"]["ci95"][0]) > 0,
              "ctrl_field": num(c["ctrl_field"]["diff"]) < 0 and num(c["ctrl_field"]["ci95"][1]) < 0}
        if stack == "g71":
            ok["w1_block_ratio"] = abs(num(b["w1_block_ratio"]) / W1_RATIO - 1) <= TOL_RATIO
    except ERRORS as e:
        ok = {"readable": False, "error": repr(e)}
    return {k: v if k == "error" else bool(v) for k, v in ok.items()}


def common_checks(s, units):
    start, end = s["inputs_sha256_start"], s["inputs_sha256_end"]
    (t_tile, t_total, _), (_, i_total, i_region) = glitch.factors("tpu"), glitch.factors("ibex")
    f = s["factors"]
    want = {f"{st}/{n}" for st in STACKS for n in (*g110.FULL_ESTS, "mlp_3seed")}
    diffs = s["front_vs_g110_max_abs_diff"]
    ok = {"evaluator_and_reference_as_recorded": all(start.get(p) == manifest.file_sha256(os.path.join(ROOT, p))
                                                     for p in PINNED_HERE),
          "not_dry_check": s["dry_check"] is False and s["split"] == "test",
          "inputs_unchanged": bool(start) and start == end and set(own()) <= set(start) and None not in start.values(),
          "g84_inputs_recorded": bool(s["g84_inputs_sha256"]),
          "factors_equal_g96": (f["tpu_total"] == t_total and f["ibex_total"] == i_total
                                and np.array_equal(f["ibex_region"], i_region) and np.array_equal(f["tpu_tile"], t_tile)),
          "orientation": s["orientation"]["mismatches"] == 0 and s["orientation"]["instances"] > 0,
          "loc_files_identical": s["loc_files_identical"] is True,
          "g96_tpu_is_g100_w1": num(s["g96_tpu_vs_g100_w1_corr"]) >= CORR,
          "front_reproduces_g110": set(diffs) == want and all(0.0 <= num(v) <= TOL_FRONT for v in diffs.values())}
    for st in STACKS:
        ok[f"{st}_front_parity"] = s["builds"][f"{st}/front"]["parity"] is True
        ok[f"{st}_unit_equal"] = s["builds"][f"{st}/unit"]["all_arrays_equal_front"] is True
        ok[f"{st}_front_shapes_counts_meta"] = unit_ok(units[(st, "front")], s["scored"][f"{st}/front"])
    return {k: bool(v) for k, v in ok.items()}


def parts(an, rec, stack, arm):
    c, peak = an[(stack, arm)]["contrasts"], an[(stack, arm)]["peak_err_K"]
    r = {n: rec[f"{stack}_ideal"]["estimators"][n]["summary"][g110.PRIMARY_DIE[stack]]["all"]["peak_err_K"]["mean_group_median"]
         for n in PANEL}
    fr_bar = PEAK_REL * min(r["field_model"], r["ridge_map"])
    panel_bar = min(r.values()) + PANEL_ADD[stack]
    fr, best = min(peak["field_model"], peak["ridge_map"]), min(peak[n] for n in PANEL)
    return {f"1a {stack}": (c["1a"]["diff"], abs(c["1a"]["diff"]) < BAR_1A[stack]),
            f"1b {stack}": (c["1b"]["diff"], c["1b"]["diff"] <= BAR_1B[stack] and c["1b"]["ci95"][1] < 0),
            f"min(field_model, ridge_map) peak {stack} <= {fr_bar:.5f}": (fr, fr <= fr_bar),
            f"panel best peak {stack} <= {panel_bar:.5f}": (best, best <= panel_bar)}


def main(run):
    if os.path.exists(os.path.join(run, "result.json")):
        raise SystemExit(f"{run}/result.json exists")
    report, gated, total_ok = {}, {}, {}
    try:
        s = json.load(open(os.path.join(run, "scores.json")))
        units = {(st, arm): g110._load_unit(os.path.join(run, "units", f"{st}_{arm}.npz"), g110.FULL_ESTS)
                 for st in STACKS for arm in ARMS}
        an = {k: analyse(u, k[0]) for k, u in units.items()}
        ok = common_checks(s, units)
        for st in STACKS:
            ok.update({f"regional/{st}/{k}": v for k, v in arm_checks(s, units, an, st, "regional").items()})
            total_ok[st] = arm_checks(s, units, an, st, "total")
        rec = json.load(open(os.path.join(ROOT, REC)))["primary"]
        for st in STACKS:
            report[f"{st}/front"] = an[(st, "front")]
            for arm in ("regional", "total"):
                p = parts(an, rec, st, arm)
                report[f"{st}/{arm}"] = {**an[(st, arm)], "parts": {k: {"value": v, "ok": o} for k, (v, o) in p.items()}}
                if arm == "regional":
                    gated.update(p)
    except ERRORS as e:
        ok = {"record_readable": False, "error": repr(e)}
    valid = all(v is True for k, v in ok.items() if k != "error") and "error" not in ok
    total_valid = bool(total_ok) and all(v is True for d in total_ok.values() for k, v in d.items() if k != "error")
    verdict = ("PASS" if all(o for _, o in gated.values()) else "FAIL") if valid else "INCONCLUSIVE"
    out = {"verdict": verdict, "valid": valid, "checks": ok, "total_checks": total_ok, "total_valid": total_valid,
           "parts": {k: {"value": v, "ok": o} for k, (v, o) in gated.items()}, "reported": report}
    g110._write_json_atomic(g110._sanitise_json(out), os.path.join(run, "result.json"))
    print(verdict, {k: v for k, v in ok.items() if v is not True} if not valid else gated, "total valid", total_valid)


if __name__ == "__main__":
    main(sys.argv[1])
