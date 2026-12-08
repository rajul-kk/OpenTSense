"""F55 evaluator test on a synthetic full record: the dry record's g75 unit copied under the five arm names.

Scores no CACTI arm. Checks that (1) the parts reproduce the g75 unit's numbers and the verdict follows from them,
(2) each validity check, flipped alone, makes the verdict INCONCLUSIVE and is the check that fires, (3) each bar,
pushed past its threshold on one arm, makes the verdict FAIL with that part not ok.
Usage (opentsense/): python gates/f55/dry/eval_synth.py gates/f55/dry/runcheck <scratch work dir>
"""
import json
import os
import shutil
import subprocess
import sys

import numpy as np

sys.path.insert(0, ".")
from gates.f55 import run as f55  # noqa: E402
from opentsense import manifest  # noqa: E402

SRC, BASE = sys.argv[1], sys.argv[2]
ARMS = f55.ARMS


def base_record(d):
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(SRC, d)
    for f in ("result.json",):
        if os.path.exists(os.path.join(d, f)):
            os.remove(os.path.join(d, f))
    s = json.load(open(os.path.join(d, "scores.json")))
    pins = json.load(open(f55.PINS))
    for i, a in enumerate(ARMS):      # the g75 scores, scaled by 1 + (i + 1) 1e-9 so each arm's payload differs,
        with np.load(os.path.join(d, "units", "cva6_g75.npz")) as z:      # relabelled as that arm's pinned build
            data = {k: (z[k] * (1 + (i + 1) * 1e-9)).astype(z[k].dtype) if z[k].dtype.kind == "f" else z[k] for k in z}
        np.savez(os.path.join(d, "units", f"cva6_{a}.npz"), **data)
        meta = json.load(open(os.path.join(d, "units", "cva6_g75.json")))
        meta["case_set"]["sha256"] = pins["builds"][a]
        json.dump(meta, open(os.path.join(d, "units", f"cva6_{a}.json"), "w"))
        s["units_sha256"][a] = manifest.file_sha256(os.path.join(d, "units", f"cva6_{a}.npz"))
        s["units_json_sha256"][a] = manifest.file_sha256(os.path.join(d, "units", f"cva6_{a}.json"))
        s["scored"][a] = dict(s["scored"]["g75"], sha256=pins["builds"][a])
    s["dry_check"], s["pins_checked"] = False, True
    for q in ("gates/f55/evaluate.py", "gates/f55/registration.md", f55.PINS):
        s["inputs_sha256_start"][q] = s["inputs_sha256_end"][q] = manifest.file_sha256(q)
    s["prechecks"] = f55.prechecks(s, pins)
    json.dump(s, open(os.path.join(d, "scores.json"), "w"))
    return s


def evaluate(d):
    subprocess.run([sys.executable, "gates/f55/evaluate.py", d], capture_output=True)
    return json.load(open(os.path.join(d, "result.json")))


def case(name, mutate=None):
    d = os.path.join(BASE, name)
    base_record(d)
    if mutate:
        mutate(d)
    return evaluate(d)


def scores(f):
    def m(d):
        p = os.path.join(d, "scores.json"); s = json.load(open(p)); f(s); json.dump(s, open(p, "w"))
    return m


def unit(arm, f):
    """Rewrite one arm's unit npz with f(dict) and record its new digest (so unit_as_recorded still holds)."""
    def m(d):
        p = os.path.join(d, "units", f"cva6_{arm}.npz")
        with np.load(p) as z:
            data = {k: z[k].copy() for k in z.keys()}
        f(data)
        np.savez(p, **data)
        sp = os.path.join(d, "scores.json"); s = json.load(open(sp))
        s["units_sha256"][arm] = manifest.file_sha256(p)
        json.dump(s, open(sp, "w"))
    return m


def copy_g75_scores(arm):
    """The g75 payload copied byte for byte under an arm's name, its digests recorded (the substitution attack)."""
    def m(d):
        shutil.copy(os.path.join(d, "units", "cva6_g75.npz"), os.path.join(d, "units", f"cva6_{arm}.npz"))
        sp = os.path.join(d, "scores.json"); s = json.load(open(sp))
        s["units_sha256"][arm] = manifest.file_sha256(os.path.join(d, "units", f"cva6_{arm}.npz"))
        json.dump(s, open(sp, "w"))
    return m


def unit_meta(arm, f):
    """Rewrite one arm's unit json with f(meta) and record its new digest."""
    def m(d):
        p = os.path.join(d, "units", f"cva6_{arm}.json")
        meta = json.load(open(p)); f(meta); json.dump(meta, open(p, "w"))
        sp = os.path.join(d, "scores.json"); s = json.load(open(sp))
        s["units_json_sha256"][arm] = manifest.file_sha256(p)
        json.dump(s, open(sp, "w"))
    return m


def bump_summary(meta):
    """Add 1e-6 to the first number in ridge_map's summary (above the 1e-9 tolerance for deterministic fits)."""
    def walk(x):
        for k, v in x.items():
            if isinstance(v, dict):
                if walk(v):
                    return True
            elif isinstance(v, float):
                x[k] = v + 1e-6
                return True
        return False
    walk(meta["estimators"]["ridge_map"]["summary"])


def bad(r):
    return sorted(k for k, v in r["checks"].items() if v is not True)


ARM = ARMS[2]
BOT, TOP = 1, 0

# 0. the runner's own gate: a gated run's state at the pre-score check (not dry, nothing scored yet) must pass every
#    check, or the gated run would abort before scoring (reviewer 2, re-check 3)
s0 = json.load(open(os.path.join(SRC, "scores.json")))
s0.update(dry_check=False, scored={}, units_sha256={}, units_json_sha256={})
pre0 = f55.prechecks(s0, f55.load_pins())
print("gated pre-score state passes:", all(v is True for v in pre0.values()), sorted(k for k, v in pre0.items() if v is not True))

# 1. baseline
r = case("baseline")
print("baseline", r["verdict"], "bad checks:", bad(r))
st = r["reported"]["g75"]["stats"]
for k in ("bot/peak_err_K/field_model", "bot/peak_err_K/mlp_3seed", "bot/peak_err_K/ridge_map",
          "top/peak_err_K/mlp_3seed", "bot/pow_rel/average"):
    print(f"  {k} = {st[k]['value']:.6f}")
print("  parts", {k: (round(x["value"], 4), x["ok"]) for k, x in r["parts"][ARM].items()})
print("  parts within 1e-6 across arms:", all(abs(r["parts"][a][k]["value"] - r["parts"][ARM][k]["value"]) < 1e-6 for a in ARMS for k in r["parts"][ARM]))
base_verdict = r["verdict"]

# 2. validity checks, one at a time (expect INCONCLUSIVE and the named check False or an error)
V = {
    "test_run_not_dry": scores(lambda s: s.__setitem__("dry_check", True)),
    "inputs_unchanged": scores(lambda s: s["inputs_sha256_end"].__setitem__("gates/f55/run.py", "0")),
    "evaluator_registration_as_recorded": scores(lambda s: [s[k].__setitem__("gates/f55/registration.md", "0")
                                                            for k in ("inputs_sha256_start", "inputs_sha256_end")]),
    "g75_rebuild_parity": scores(lambda s: s.__setitem__("g75_rebuild_parity", False)),
    "g71_as_pinned": scores(lambda s: s.__setitem__("g71_sha256", "0")),
    "plumbing": scores(lambda s: s["plumbing_max_dT_K"].__setitem__(next(iter(s["plumbing_max_dT_K"])), 1.0)),
    "g75_map_parity": scores(lambda s: s.__setitem__("g75_map_parity_max_W", 1e-9)),
    "builds_60_test_3_groups": scores(lambda s: s["builds"][ARM].__setitem__("cases", 59)),
    "recorded_prechecks_agree": scores(lambda s: s["prechecks"].__setitem__("plumbing", False)),
    "not_aborted": scores(lambda s: s.__setitem__("aborted", "x")),
    "g75_scores_equal_g110": scores(lambda s: s["g75_vs_g110_max_abs_diff"].__setitem__("ridge_map", 1e-8)),
    f"{ARM}/unit_as_recorded": scores(lambda s: s["units_sha256"].__setitem__(ARM, "0")),
    f"{ARM}/unit_matches_build": scores(lambda s: s["builds"][ARM].__setitem__("group_order", s["builds"][ARM]["group_order"][::-1])),
    f"{ARM}/finite": unit(ARM, lambda z: z["bayes_lw/rmse_K"].__setitem__((0, 0), np.nan)),
    "builds_as_pinned": scores(lambda s: s["builds"][ARM].__setitem__("sha256", s["builds"]["g75"]["sha256"])),
    "inputs_as_reviewed": scores(lambda s: [s[k].__setitem__("gates/g109/check.py", "0")
                                            for k in ("inputs_sha256_start", "inputs_sha256_end")]),
    "inputs_as_reviewed(unpinned input)": scores(lambda s: [s[k].__setitem__("opentsense/unpinned.py", "a" * 64)
                                                            for k in ("inputs_sha256_start", "inputs_sha256_end")]),
    "pins_checked": scores(lambda s: s.__setitem__("pins_checked", False)),
    "g75_unit_equals_g110": unit_meta("g75", bump_summary),
    f"{ARM}/bar_operands_finite": unit(ARM, lambda z: z["average/peak_err_K"].__setitem__((slice(None), 1), np.inf)),
    "plumbing(-inf)": scores(lambda s: s["plumbing_max_dT_K"].__setitem__("bot", float("-inf"))),
    "g75_scores_equal_g110(-inf)": scores(lambda s: s["g75_vs_g110_max_abs_diff"].__setitem__("bayes_ref", float("-inf"))),
    "recorded_prechecks_agree(empty)": scores(lambda s: s.__setitem__("prechecks", {})),
    "recorded_prechecks_agree(1 for True)": scores(lambda s: s["prechecks"].__setitem__("plumbing", 1)),
    "arm_scores_distinct": copy_g75_scores(ARM),
    f"{ARM}/build_as_pinned": lambda d: shutil.copy(os.path.join(d, "build", "cva6_g75.npz"),
                                                    os.path.join(d, "build", f"cva6_{ARM}.npz")),
    f"{ARM}/finite(negative)": unit(ARM, lambda z: z["ridge_map/peak_err_K"].__setitem__((0, 1), -5.0)),
    "omp_threads_as_g110": scores(lambda s: s.__setitem__("omp_num_threads", "12")),
    "versions_as_pinned": scores(lambda s: s["versions"].__setitem__("numpy", "0")),
    "scored_all_six": scores(lambda s: s["scored"].pop(ARM)),
    "g75_unit_equals_g110(arrays)": unit("g75", lambda z: z["ridge_map/peak_err_K"].__setitem__((slice(None), 1), 10.0)),
    "g75_scores_equal_g110(arrays)": scores(lambda s: s["g75_arrays_vs_g110_max_abs_diff"].__setitem__("mlp/pow_rel", 1e-5)),
    "error(BadZipFile)": lambda d: (lambda p: open(p, "r+b").truncate(os.path.getsize(p) // 2))(
        os.path.join(d, "units", f"cva6_{ARM}.npz")),
}
print("\nvalidity flips")
for name, m in V.items():
    r = case("v_" + name.replace("/", "_").replace("(", "_").replace(")", ""), m)
    want = name.split("(")[0]          # "(...)" names a variant of the same check
    fired = (want == "error" and "BadZipFile" in str(r["checks"].get("error"))) or r["checks"].get(want) is False
    print(f"  {name:42s} {r['verdict']:13s} fired={fired} bad={bad(r)}")


# 3. bars, one at a time on one arm (expect FAIL and that part not ok)
def scale(key, die, f):
    return unit(ARM, lambda z: z[key].__setitem__((slice(None), die), z[key][:, die] * f))


B = {
    "bot_peak/field_model": scale("field_model/peak_err_K", BOT, 100.0),
    "bot_ranking": scale("average/peak_err_K", BOT, 0.0),
    "top_mlp_peak": unit(ARM, lambda z: [z[f"{k}/peak_err_K"].__setitem__((slice(None), TOP), 99.0)
                                         for k in ("mlp", "mlp_s1", "mlp_s2")]),
    "top_mlp_margin": scale("ridge_map/peak_err_K", TOP, 0.0),
    "bot_pow_near_average": scale("bayes_lw/pow_rel", BOT, 0.0),
}
print("\nbar pushes on", ARM)
for name, m in B.items():
    r = case("b_" + name.replace("/", "_"), m)
    p = r["parts"].get(ARM, {}).get(name, {})
    print(f"  {name:24s} {r['verdict']:13s} part ok={p.get('ok')} value={p.get('value')} bad={bad(r)}")
print("\nbaseline verdict", base_verdict)
