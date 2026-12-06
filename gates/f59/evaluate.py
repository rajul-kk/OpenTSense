"""Score F59 from <run>/scores.json against registration.md; writes <run>/result.json.

Gated (no-carrier arm, G107's budget on chips 31-40, buried die's field RMSE, mean over chips):
  D1  bot2/uniform <= 0.65 K (indep) / 0.69 K (corr0.8_3mm), and bot2/uniform - bot8/uniform <= +0.25 K on both
  D2  indep: bot2/greedy_a - bot8/uniform <= -0.25, bot2/greedy_a <= 0.75, bot2/uniform - bot2/greedy_a >= 0.25;
      both offsets: bot4/greedy_a - bot8/uniform <= -0.25 and bot4/greedy_a <= 0.65 / 0.69
Any failed validity check makes the result INCONCLUSIVE. G110's estimators and the k 3 / k 30 / carrier arms are
reported, not gated.

Usage (repo root): python gates/f59/evaluate.py <run dir>
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f59.run import ARMS, CHIPS, DRY_G107, PARENT_SHA, WHICH  # noqa: E402
from gates.g107.evaluate import COUNTS, JOINT, OFFSETS, REF, write_json  # noqa: E402

ABS_K = {"indep": 0.65, "corr0.8_3mm": 0.69}
TOL_K, GAIN_K, BOT2_GREEDY_K = 0.25, 0.25, 0.75
PLUMB_K, ICE_K, ICE_REL = 0.005, 0.50, 0.015
RISE = {"g71": (5.0, 0.10), "s2": (1.0, 0.02)}          # logic-die peak rise must exceed both (K, fraction)
FM_SETS = ("bot8/uniform", "bot2/greedy_a", "bot4/greedy_a", "joint12/greedy_a", "joint16/greedy_a")
OWN = ["gates/f59/run.py", "gates/f59/variant.py", "gates/f59/cases.py", DRY_G107]
DIES = {"g71": {"top", "bot"}, "s2": {f"d{i}" for i in range(8)} | {"base"}}


def rises(front, bs, stack):
    k, f = RISE[stack]
    return bs - front > k and bs - front > f * front


def checks(d, dry):
    """{check: bool}, every validity condition of the registration; dry: the dry run's G107 record."""
    g = d["runs"]["gated"]
    b = g["g107"]
    runs = b.get("runs", {})
    sets = list(COUNTS) + list(JOINT)
    vals = [r[x][die] for r in runs.values() for x in ("rmse_K", "average_rmse_K") for die in ("top", "bot")]
    ice = d["ice_check"]["bot"]
    s = {k: g["g110"][k]["sanity"] for k in ("g71", "s2")}
    start, end = d["inputs_sha256_start"], d["inputs_sha256_end"]
    return {
        "inputs_unchanged": bool(start) and start == end and set(OWN) <= set(start) and None not in start.values(),
        "frontside_parity": all(d["frontside_parity"].get(w) == PARENT_SHA[w] for w in WHICH),
        "plumbing": ({k: set(v) for k, v in g["plumbing_max_dT_K"].items()} == DIES
                     and all(v <= PLUMB_K for st in g["plumbing_max_dT_K"].values() for v in st.values())),
        "ice_is_this_capture": d["ice_check"]["ref_sha256"] == d["gated_g71_ref_sha256"],
        "ice": ice["bspdn_max_abs_K"] <= ICE_K and ice["bspdn_max_abs_K"] <= ICE_REL * ice["bspdn_peak_pact"],
        "peak_rise": set(g["peak"]) == set(RISE)
        and all(rises(p["frontside_K"], p["bspdn_K"], k) for k, p in g["peak"].items()),
        "peak_rule_trips_on_frontside": set(g["peak"]) == set(RISE)
        and not any(rises(p["frontside_K"], p["frontside_K"], k) for k, p in g["peak"].items()),
        "g107_case_set_as_dry": b.get("case_set_sha256") == dry["case_set_sha256"],
        "g107_sites_as_dry": all(b.get(k) == dry[k] for k in ("sites", "buried_die", "placement_noise_K")),
        "g107_chips": b.get("chips") == list(CHIPS), "g107_salt": b.get("salt") == 107,
        "g107_profile": b.get("profile") == "ring_osc", "g107_offsets": b.get("offsets") == OFFSETS,
        "g107_complete": b.get("complete") is True, "g107_inputs_unchanged": b.get("inputs_unchanged") is True,
        "g107_run_files_hashed": set(OWN) <= set(b.get("inputs_sha256", {})),
        "g107_all_runs": len(runs) == len(OFFSETS) * len(sets) * len(CHIPS)
        and all(f"{o}/{x}/{c}" in runs for o in OFFSETS for x in sets for c in CHIPS),
        "g107_finite": bool(vals) and bool(np.all(np.isfinite(vals))),
        "field_model_beats_average": all(runs[f"{o}/{x}/{c}"]["vs_average"]["bot"]["ci95"][1] < 0
                                         for o in OFFSETS for x in FM_SETS for c in CHIPS
                                         if f"{o}/{x}/{c}" in runs),
        "g110_field_model_beats_average": all(s[k]["field_model - average (peak)"]["ci95"][1] < 0 for k in s),
        "g110_strong_ridge_worse": all(s[k]["ridge_map_a10000 - ridge_map (peak)"]["ci95"][0] > 0 for k in s),
        "all_arms": set(d["runs"]) == set(ARMS)}


def main(run):
    try:
        d = json.load(open(os.path.join(run, "scores.json")))
        ok = checks(d, json.load(open(os.path.join(ROOT, DRY_G107))))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:   # a broken record: no result
        ok = {"record_readable": False, "error": repr(e)}
    if not all(v is True for v in ok.values()):
        out = {"verdict": "INCONCLUSIVE", "valid": False, "checks": ok}
        write_json(out, os.path.join(run, "result.json"))
        print(out["verdict"], {k: v for k, v in ok.items() if v is not True})
        return

    def mean(arm, o, s):
        r = d["runs"][arm]["g107"]["runs"]
        return float(np.mean([r[f"{o}/{s}/{c}"]["rmse_K"]["bot"] for c in CHIPS]))

    def m(o, s):
        return mean("gated", o, s)
    parts = {"D1": {}, "D2": {}}
    for o, a in ABS_K.items():
        parts["D1"][f"bot2/uniform <= {a} ({o})"] = (m(o, "bot2/uniform"), m(o, "bot2/uniform") <= a)
        gap = m(o, "bot2/uniform") - m(o, REF)
        parts["D1"][f"bot2/uniform - bot8 <= +{TOL_K} ({o})"] = (gap, gap <= TOL_K)
        gap = m(o, "bot4/greedy_a") - m(o, REF)
        parts["D2"][f"bot4/greedy_a - bot8 <= -{GAIN_K} ({o})"] = (gap, gap <= -GAIN_K)
        parts["D2"][f"bot4/greedy_a <= {a} ({o})"] = (m(o, "bot4/greedy_a"), m(o, "bot4/greedy_a") <= a)
    o = "indep"
    gap = m(o, "bot2/greedy_a") - m(o, REF)
    parts["D2"][f"bot2/greedy_a - bot8 <= -{GAIN_K} ({o})"] = (gap, gap <= -GAIN_K)
    parts["D2"][f"bot2/greedy_a <= {BOT2_GREEDY_K} ({o})"] = (m(o, "bot2/greedy_a"), m(o, "bot2/greedy_a") <= BOT2_GREEDY_K)
    gain = m(o, "bot2/uniform") - m(o, "bot2/greedy_a")
    parts["D2"][f"bot2/uniform - bot2/greedy_a >= {GAIN_K} ({o})"] = (gain, gain >= GAIN_K)
    verdicts = {k: "PASS" if all(ok_ for _, ok_ in v.values()) else "FAIL" for k, v in parts.items()}
    rep = {arm: {"peak": r["peak"], "plumbing_max_dT_K": r["plumbing_max_dT_K"], "g110": r["g110"],
                 "g107_mean_bot_rmse_K": {o: {s: mean(arm, o, s) for s in list(COUNTS) + list(JOINT)} for o in OFFSETS}}
           for arm, r in d["runs"].items()}
    out = {"verdict": verdicts, "valid": True, "checks": ok,
           "parts": {k: {n: {"value_K": v, "ok": ok_} for n, (v, ok_) in p.items()} for k, p in parts.items()},
           "ice_check": d["ice_check"], "reported": rep}
    write_json(out, os.path.join(run, "result.json"))
    print(verdicts, {n: round(v, 3) for p in parts.values() for n, (v, _) in p.items()})


if __name__ == "__main__":
    main(sys.argv[1])
