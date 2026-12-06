"""Score F53 from <run>/scores.json against registration.md.

Usage (repo root): python gates/f53/evaluate.py <run dir>          (the gated run: chips 31-40)
                   python gates/f53/evaluate.py <run dir> --dry    (any chips; verdict DRY, never a gate verdict)
"""
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense.manifest import file_sha256, write_json  # noqa: E402

_spec = importlib.util.spec_from_file_location("f53run", os.path.join(HERE, "run.py"))
_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_run)
AS, CANFAIL, ETAS, GATED, PARITY_CHIPS, SALT = _run.AS, _run.CANFAIL, _run.ETAS, _run.GATED, _run.PARITY_CHIPS, _run.SALT

G84_SHA = "f5941ad74a0d62f256c052607607be24985eaaa3c43fffe3fa10514a677f6e7c"
G106_RECORD = os.path.join(ROOT, "gates", "g106", "record", "result.json")
N_BOOT, DIES, CHIPS = 10000, ("top", "bot"), list(range(31, 41))
NEED_PASS, MAX_RMSE_K = 9, 1.0          # bar: >= 9 of 10 chips on both dies, and mean field RMSE <= 1.0 K per die
MAX_CANFAIL = 2                         # validity: the can-fail arm beats the average on <= 2 chips per die
PARITY_TOL_K = 1e-12


def arm(A, eta_bar, told="inflated"):
    return f"eta{eta_bar:g}/A{A:g}/{told}"


def numbers(r):
    """Every number the verdict or the report reads from one run, both dies."""
    for die in DIES:
        for est in ("field_model", "average"):
            for metric in ("rmse_K", "peak_err_K"):
                yield r[est][die]["all"][metric]["mean_group_median"]
        yield from r["vs_average"][die]["rmse_K"]["ci95"]
        yield r["field_bias_K"][die]
    yield r["noise_K"]


def provenance_ok(run):
    """The run's recorded inputs equal the files now on disk (what this evaluation reads is what the run used)."""
    try:
        h = json.load(open(os.path.join(run, "manifest.json")))["inputs_sha256"]
    except (OSError, KeyError, ValueError):
        return False
    return bool(h) and all(v is not None and os.path.exists(os.path.join(ROOT, p))
                           and file_sha256(os.path.join(ROOT, p)) == v for p, v in h.items())


def main(run, dry=False):
    d = json.load(open(os.path.join(run, "scores.json")))
    runs, chips = d.get("runs", {}), d.get("chips")
    names = ["regulated", "static"] + [arm(A, e, t) for e in ETAS for A in AS for t in ("inflated", "fixed")]
    names.append("floor_seed2/inflated")
    present = (isinstance(chips, list) and bool(chips) and all(f"{n}/{k}" in runs for n in names for k in chips)
               and all(f"parity_regulated/{k}" in runs for k in PARITY_CHIPS))
    boot = present and all(r.get("n_boot") == N_BOOT for r in runs.values())
    try:
        finite = present and all(np.isfinite(x) for r in runs.values() for x in numbers(r))
    except (KeyError, TypeError):
        finite = False
    usable = present and finite                 # nothing below reads a run with a missing or non-finite number

    def below(name, die, ks=None):
        return sum(runs[f"{name}/{k}"]["vs_average"][die]["rmse_K"]["ci95"][1] < 0 for k in (ks or chips))

    def mean(name, die, est="field_model", metric="rmse_K", ks=None):
        return float(np.mean([runs[f"{name}/{k}"][est][die]["all"][metric]["mean_group_median"] for k in (ks or chips)]))

    parity = None
    if usable:
        g106 = json.load(open(G106_RECORD))["reported"]["asap7_ring/regulated"]["field_rmse_K"]
        parity = {die: {"f53": mean("parity_regulated", die, ks=PARITY_CHIPS), "g106": g106[die]} for die in DIES}
    canfail = {die: below(arm(*CANFAIL), die) for die in DIES} if usable else None
    checks = {"case_set": d.get("case_set_sha256") == G84_SHA, "chips": dry or chips == CHIPS, "salt": d.get("salt") == SALT,
              "arms_present": present, "n_boot": boot, "finite": finite,
              "provenance": dry or provenance_ok(run),
              "parity_g106": bool(parity) and all(abs(v["f53"] - v["g106"]) <= PARITY_TOL_K for v in parity.values()),
              "canfail_fails": bool(canfail) and all(n <= MAX_CANFAIL for n in canfail.values())}
    valid = all(checks.values())
    out = {"valid": valid, "checks": checks, "parity": parity, "canfail_chips_below_average": canfail}
    if usable:
        g = arm(*GATED)
        counts = {die: below(g, die) for die in DIES}
        rmse = {die: mean(g, die) for die in DIES}
        ok = all(counts[die] >= NEED_PASS and rmse[die] <= MAX_RMSE_K for die in DIES)
        out["gated"] = {"arm": g, "ok": ok, "need_chips": NEED_PASS, "max_rmse_K": MAX_RMSE_K,
                        "chips_field_below_average": counts, "field_rmse_K": rmse}
        out["reported"] = {n: {"chips_field_below_average": {die: below(n, die) for die in DIES},
                               "field_rmse_K": {die: mean(n, die) for die in DIES},
                               "field_peak_err_K": {die: mean(n, die, metric="peak_err_K") for die in DIES},
                               "average_rmse_K": {die: mean(n, die, est="average") for die in DIES},
                               "field_bias_K": {die: float(np.mean([runs[f"{n}/{k}"]["field_bias_K"][die] for k in chips]))
                                                for die in DIES},
                               "noise_K_told": float(np.mean([runs[f"{n}/{k}"]["noise_K"] for k in chips]))}
                           for n in names}
        out["corners"] = [runs[f"regulated/{k}"]["corner"] for k in chips]
        out["droop_mV"], out["p_inside_test"] = d.get("droop_mV"), d.get("p_inside_test")
    out["verdict"] = ("DRY (counts only, no verdict)" if dry else "INCONCLUSIVE" if not valid
                      else "PASS" if out["gated"]["ok"] else "FAIL")
    write_json(out, os.path.join(run, "result.json"))
    print(out["verdict"], checks, out.get("gated"))


if __name__ == "__main__":
    main(sys.argv[1], dry="--dry" in sys.argv[2:])
