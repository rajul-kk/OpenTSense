"""F55 evaluation: scores.json and units/ of a run -> result.json (verdict PASS / FAIL / INCONCLUSIVE).

Statistic: per estimator, the mean over cva6's 3 groups (k0-k2) of the group median (G110's; mlp_3seed the mean of the
three seeds' group medians). Every bar must hold on every CACTI arm. No bootstrap CI gates (3 groups give only 10
distinct resamples). Usage (repo root): python gates/f55/evaluate.py <run_dir>
"""
import hashlib
import json
import os
import sys
import zlib
from zipfile import BadZipFile

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from gates.f55 import run as f55  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense import manifest  # noqa: E402

ARMS = ("itrs-hpx1.0", "itrs-hpx0.5", "itrs-hpx0.25", "itrs-lstpx1.0", "itrs-lopx1.0")
ALL = f55.ALL
POWER = ("ridge_map", "bayes_ref", "mlp_3seed", "bayes_power", "bayes_lw")
BOT_PEAK = {"field_model": 0.2266, "mlp_3seed": 0.2394, "ridge_map": 0.50}
STRONG, WEAK, RANK_MARGIN = ("field_model", "mlp_3seed", "ridge_map"), ("bayes_ref", "ridge_map_a10000", "average"), 0.50
TOP_MLP, TOP_MARGIN = 1.50, 0.50
POW_FLOOR, POW_FRAC = 0.20, 0.70
GROUPS = ["cva6_k0", "cva6_k1", "cva6_k2"]
NOT_POWER = ("field_model",)          # the field model predicts no power map: its pow_rel / total_rel are nan
PINNED_HERE = ("gates/f55/evaluate.py", "gates/f55/registration.md", f55.PINS)
NEAR_AVERAGE = 0.10                   # reviewer 2's report marker: |pow_rel - average's| <= 0.10 is "near baseline"


def group_meds(u, name, metric, di):
    """{group: median} for one estimator (mlp_3seed: mean of the seeds' group medians)."""
    if name == "mlp_3seed":
        return g110.mlp3_group_medians(u["per"], metric, di, u["groups"])
    return {str(k): float(v) for k, v in g110.group_medians(u["per"][name][metric][:, di], u["groups"]).items()}


def stats(u):
    """Per die, metric and estimator: mean of group medians, the group medians and leave-one-kernel-out means."""
    out = {}
    for di, d in enumerate(u["dies"]):
        for metric in ("peak_err_K", "pow_rel"):
            for n in ALL:
                if metric == "pow_rel" and n in NOT_POWER:
                    continue
                g = group_meds(u, n, metric, di)
                out[f"{d}/{metric}/{n}"] = {"value": float(np.mean(list(g.values()))) if g else float("nan"),
                                            "groups": {k: g[k] for k in sorted(g)},
                                            "leave_one_out": {k: float(np.mean([g[j] for j in g if j != k])) for k in g}}
            if metric == "pow_rel":          # reported only: signed gap to the arm's average, and the near marker
                avg = out[f"{d}/pow_rel/average"]["value"]
                for n in ALL:
                    if n not in NOT_POWER + ("average",):
                        x = out[f"{d}/pow_rel/{n}"]
                        x["gap_to_average"] = x["value"] - avg
                        x["near_average"] = bool(abs(x["gap_to_average"]) <= NEAR_AVERAGE)
    return out


def bars(s):
    v = lambda d, m, n: s[f"{d}/{m}/{n}"]["value"]
    p = {f"bot_peak/{n}": {"value": v("bot", "peak_err_K", n), "bar": b, "ok": v("bot", "peak_err_K", n) <= b}
         for n, b in BOT_PEAK.items()}
    worst, best = max(v("bot", "peak_err_K", n) for n in STRONG), min(v("bot", "peak_err_K", n) for n in WEAK)
    p["bot_ranking"] = {"value": best - worst, "bar": RANK_MARGIN, "ok": best - worst >= RANK_MARGIN,
                        "worst_strong": worst, "best_weak": best}
    mt = v("top", "peak_err_K", "mlp_3seed")
    p["top_mlp_peak"] = {"value": mt, "bar": TOP_MLP, "ok": mt <= TOP_MLP}
    gap = min(v("top", "peak_err_K", n) for n in ("field_model", "ridge_map")) - mt
    p["top_mlp_margin"] = {"value": gap, "bar": TOP_MARGIN, "ok": gap >= TOP_MARGIN}
    lo, avg = min(v("bot", "pow_rel", n) for n in POWER), v("bot", "pow_rel", "average")
    floor = max(POW_FLOOR, POW_FRAC * avg)
    p["bot_pow_near_average"] = {"value": lo, "bar": floor, "ok": lo >= floor, "average": avg}
    for x in p.values():
        x["ok"] = bool(x["ok"]) and bool(np.isfinite(x["value"]))
    return p


def finite(u):
    """Every per-case metric present, (60, 2), finite and >= 0 for every estimator (the field model's power metrics
    exempt: it predicts no power map)."""
    want = lambda n: [m for m in g110.metrics.METRICS if not (n in NOT_POWER and m in ("pow_rel", "total_rel"))]
    ok = lambda x: np.shape(x) == (60, 2) and bool(np.isfinite(x).all()) and bool((x >= 0).all())
    return all(m in u["per"][n] and ok(u["per"][n][m]) for n in g110.FULL_ESTS for m in want(n))


def load_unit(path):
    """G110's unit loader, metrics in float64 (no float32 overflow in the aggregates)."""
    u = g110._load_unit(path, g110.FULL_ESTS)
    u["per"] = {n: {m: np.asarray(x, np.float64) for m, x in d.items()} for n, d in u["per"].items()}
    return u


def content_digest(u):
    """sha256 of the per-case metric values (not the file), so a repacked copy of another arm's scores matches."""
    h = hashlib.sha256()
    for n in sorted(u["per"]):
        for m in sorted(u["per"][n]):
            h.update(f"{n}/{m}".encode()); h.update(np.ascontiguousarray(u["per"][n][m]).tobytes())
    return h.hexdigest()


def main(run):
    checks, report, parts = {}, {}, {}
    try:
        s = json.load(open(os.path.join(run, "scores.json")))
        start, end = s["inputs_sha256_start"], s["inputs_sha256_end"]
        checks["test_run_not_dry"] = s["dry_check"] is False
        checks["inputs_unchanged"] = bool(start) and start == end and None not in start.values() and set(f55.own()) <= set(start)
        checks["evaluator_registration_as_recorded"] = all(start.get(q) == manifest.file_sha256(os.path.join(ROOT, q)) for q in PINNED_HERE)
        checks["live_inputs_as_recorded"] = all(start.get(p) == v for p, v in f55.inputs().items())
        checks["arms_as_registered"] = tuple(f55.ARMS) == ARMS
        checks["pins_checked"] = s["pins_checked"] is True
        pins = json.load(open(os.path.join(ROOT, f55.PINS)))
        checks["pins_complete"] = f55.pins_complete(pins)
        pre = f55.prechecks(s, pins if checks["pins_complete"] else None)
        checks.update(pre)
        checks["recorded_prechecks_agree"] = s["prechecks"] == pre and all(v is True for v in s["prechecks"].values())
        checks["not_aborted"] = "aborted" not in s
        checks["scored_all_six"] = set(s["scored"]) == {"g75", *ARMS} and all(   # after scoring, so here, not in prechecks
            s["scored"][a]["sha256"] == s["builds"][a]["sha256"] for a in s["scored"])
        checks["g75_scores_equal_g110"] = (f55.score_parity_ok(s["g75_vs_g110_max_abs_diff"])
                                           and f55.arrays_parity_ok(s["g75_arrays_vs_g110_max_abs_diff"]))
        g110_cva6 = json.load(open(os.path.join(ROOT, f55.G110_CVA6)))
        digests = {}
        for a in ("g75", *ARMS):
            unit = os.path.join(run, "units", f"cva6_{a}.npz")
            built = CaseSet.load(os.path.join(run, "build", f"cva6_{a}.npz"))   # the build itself, not its record
            checks[f"{a}/build_as_pinned"] = (checks["pins_complete"] and built.sha256() == pins["builds"][a]
                                              and [str(g) for g in built.group] == s["builds"][a]["group_order"])
            checks[f"{a}/unit_as_recorded"] = (manifest.file_sha256(unit) == s["units_sha256"][a]
                                               and manifest.file_sha256(unit[:-4] + ".json") == s["units_json_sha256"][a])
            u = load_unit(unit)
            checks[f"{a}/unit_matches_build"] = (u["meta"]["case_set"]["sha256"] == s["builds"][a]["sha256"]
                                                 and u["meta"]["case_set"]["n_scored"] == 60 and u["dies"] == ["top", "bot"]
                                                 and [str(g) for g in u["groups"]] == s["builds"][a]["group_order"])
            checks[f"{a}/finite"] = finite(u)
            digests[a] = content_digest(u)
            if a == "g75":                    # parity recomputed from the unit itself, arrays and summaries
                est = u["meta"]["estimators"]
                diff = {n: f55.summary_diff(g110_cva6["estimators"].get(n, {}).get("summary", {}),
                                            est.get(n, {}).get("summary", {}))
                        for n in sorted(set(g110_cva6["estimators"]) | set(est))}
                checks["g75_unit_equals_g110"] = (f55.score_parity_ok(diff) and set(est) == set(g110_cva6["estimators"])
                                                  and f55.arrays_parity_ok(f55.g75_array_diff(unit))
                                                  and u["meta"]["case_set"] == g110_cva6["case_set"])
            st = stats(u)
            report[a] = {"stats": st}
            if a != "g75":
                parts[a] = bars(st)
                checks[f"{a}/bar_operands_finite"] = (all(bool(np.isfinite(x["value"])) for x in st.values())
                                                      and all(bool(np.isfinite(x[k])) for x in parts[a].values()
                                                              for k in x if k != "ok"))
        checks["arm_scores_distinct"] = len(set(digests.values())) == len(digests)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, IndexError, EOFError, zlib.error,
            OverflowError, ZeroDivisionError, BadZipFile) as e:
        checks["error"] = f"{type(e).__name__}: {e}"
    valid = bool(checks) and "error" not in checks and all(v is True for v in checks.values())
    passed = valid and set(parts) == set(ARMS) and all(x["ok"] for p in parts.values() for x in p.values())
    verdict = "INCONCLUSIVE" if not valid else ("PASS" if passed else "FAIL")
    res = {"gate": "F55", "verdict": verdict, "valid": valid, "checks": checks, "parts": parts, "reported": report}
    manifest.write_json(g110._sanitise_json(res), os.path.join(run, "result.json"))
    print(verdict, {a: {k: round(x["value"], 4) for k, x in p.items()} for a, p in parts.items()})


if __name__ == "__main__":
    main(sys.argv[1])
