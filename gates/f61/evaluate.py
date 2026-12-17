"""Score F61 from <run>/scores.json against registration.md.

Gated (both dies, regulated supply, chips 41-50):
  ranking     unmodelled and calibrated: the field model's RMSE below the average's (95% interval < 0) on >= 9 chips
  unmodelled  on every chip, field RMSE minus the same chip's 'off' field RMSE <= 0.10 K
  calibrated  that paired increase: mean over chips <= 0.05 K and every chip <= 0.10 K
Validity (INCONCLUSIVE): G84's case set, chips, salt, every run present, 10,000 resamples, every number read finite,
unmodelled and control told off's noise, the same corner per chip in every profile and supply, all three corners drawn, G106 parity (chips 21-30, salt 106:
mean field RMSE to 1e-12 K, corners and 10 / 10 wins), the recorded inputs equal the files evaluated, and the control
(off + 15 x (unmodelled - off)) fails even the looser unmodelled bar (mean increase > 0.20 K or a chip > 0.25 K) on
both dies.

Usage (repo root): python gates/f61/evaluate.py <run dir>          (the gated run: chips 41-50)
                   python gates/f61/evaluate.py <run dir> --dry    (any chips; verdict DRY, never a gate verdict)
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

_spec = importlib.util.spec_from_file_location("f61run", os.path.join(HERE, "run.py"))
_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_run)

G84_SHA = "f5941ad74a0d62f256c052607607be24985eaaa3c43fffe3fa10514a677f6e7c"
G106_PARITY_K = {"top": 0.2787421800606584, "bot": 0.3209466191934078}   # G106's record, fixed in registration.md
REQUIRED_INPUTS = (set(_run.OWN) | set(_run.DERIVES.values())
                   | {"gates/g106/run.py", "gates/g106/evaluate.py", "gates/g106/registration.md",
                      "gates/g84/make_cases.py", "opentsense/bench/score.py", "opentsense/bench/readings.py",
                      "opentsense/estimate/sensor_circuit.py"})
G106_PARITY_CORNERS = ["ff"] * 6 + ["tt"] * 2 + ["ss"] * 2          # G106's chips 21-30 at salt 106
N_BOOT, DIES, CHIPS, CORNERS = 10000, ("top", "bot"), list(range(41, 51)), {"tt", "ss", "ff"}
PROFILES, SUPPLIES = ("off", "unmodelled", "calibrated", "control"), ("regulated", "core_g97")
NEED_WINS = 9
UNMODELLED_MAX_K = 0.10
CALIBRATED_MEAN_K, CALIBRATED_MAX_K = 0.05, 0.10
CONTROL_MEAN_K, CONTROL_MAX_K = 0.20, 0.25           # the control must exceed one of these on each die
PARITY_TOL_K = 1e-12


def numbers(r):
    """Every number the verdict or the report reads from one run, both dies."""
    if r["corner"] not in CORNERS:
        raise ValueError("corner")
    for die in DIES:
        ci = r["vs_average"][die]["rmse_K"]["ci95"]
        if len(ci) != 2 or not ci[0] <= ci[1]:
            raise ValueError("interval")
        for est in ("field_model", "average"):
            for metric in ("rmse_K", "peak_err_K"):
                yield r[est][die]["all"][metric]["mean_group_median"]
        yield from ci
    yield r["noise_K"]


def provenance_ok(run):
    """The run's recorded inputs equal the files now on disk (what this evaluation reads is what the run used)."""
    try:
        h = json.load(open(os.path.join(run, "manifest.json")))["inputs_sha256"]
    except (OSError, KeyError, ValueError):
        return False
    return REQUIRED_INPUTS <= set(h) and all(v is not None and os.path.exists(os.path.join(ROOT, p))
                           and file_sha256(os.path.join(ROOT, p)) == v for p, v in h.items())


def main(run, dry=False):
    try:
        d = json.load(open(os.path.join(run, "scores.json")))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    runs, chips = d.get("runs", {}), d.get("chips")
    names = [f"{p}/{s}" for p in PROFILES for s in SUPPLIES]
    present = (isinstance(chips, list) and bool(chips) and all(f"{n}/{k}" in runs for n in names for k in chips)
               and all(f"parity_off/regulated/{k}" in runs for k in _run.PARITY_CHIPS))
    try:
        boot = present and all(r["n_boot"] == N_BOOT and all(r["vs_average"][die]["rmse_K"]["n_boot"] == N_BOOT
                                                             for die in DIES) for r in runs.values())
        finite = present and all(np.isfinite(x) for r in runs.values() for x in numbers(r))
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        boot = finite = False
    usable = present and finite                 # nothing below reads a run with a missing or non-finite number

    def rmse(name, k, die):
        return runs[f"{name}/{k}"]["field_model"][die]["all"]["rmse_K"]["mean_group_median"]

    def wins(name, die, ks=None):
        return sum(runs[f"{name}/{k}"]["vs_average"][die]["rmse_K"]["ci95"][1] < 0 for k in (ks or chips))

    def increase(name, die, supply="regulated"):
        return [rmse(f"{name}/{supply}", k, die) - rmse(f"off/{supply}", k, die) for k in chips]

    checks = {"case_set": d.get("case_set_sha256") == G84_SHA, "chips": dry or chips == CHIPS,
              "salt": d.get("salt") == _run.SALT, "c_control": d.get("c_control") == _run.C_CONTROL,
              "runs_present": present, "n_boot": boot, "finite": finite, "provenance": dry or provenance_ok(run)}
    out = {}
    if usable:
        corners = {k: {runs[f"{n}/{k}"]["corner"] for n in names} for k in chips}
        checks["told_off_noise"] = all(runs[f"{n}/{s}/{k}"]["noise_K"] == runs[f"off/{s}/{k}"]["noise_K"]
                                       for n in _run.TOLD_OFF for s in SUPPLIES for k in chips)
        checks["paired_corners"] = all(len(v) == 1 for v in corners.values())
        checks["all_corners_drawn"] = dry or {next(iter(v)) for v in corners.values()} == CORNERS
        g106 = G106_PARITY_K
        par = {die: float(np.mean([rmse("parity_off/regulated", k, die) for k in _run.PARITY_CHIPS])) for die in DIES}
        checks["parity_g106"] = (all(abs(par[die] - g106[die]) <= PARITY_TOL_K for die in DIES)
                                 and [runs[f"parity_off/regulated/{k}"]["corner"] for k in _run.PARITY_CHIPS]
                                 == G106_PARITY_CORNERS
                                 and all(wins("parity_off/regulated", die, _run.PARITY_CHIPS) == 10 for die in DIES))
        ctl = {die: increase("control", die) for die in DIES}
        checks["control_fails"] = all(np.mean(v) > CONTROL_MEAN_K or max(v) > CONTROL_MAX_K for v in ctl.values())
        um = {die: increase("unmodelled", die) for die in DIES}
        cal = {die: increase("calibrated", die) for die in DIES}
        win = {n: {die: wins(f"{n}/regulated", die) for die in DIES} for n in ("unmodelled", "calibrated")}
        bars = {"ranking": all(v >= NEED_WINS for w in win.values() for v in w.values()),
                "unmodelled": all(max(v) <= UNMODELLED_MAX_K for v in um.values()),
                "calibrated": all(np.mean(v) <= CALIBRATED_MEAN_K and max(v) <= CALIBRATED_MAX_K for v in cal.values())}
        out["gated"] = {"ok": all(bars.values()), "bars": bars, "wins": win,
                        "unmodelled_increase_K": um, "calibrated_increase_K": cal}
        out["parity"] = {die: {"f61": par[die], "g106": g106[die]} for die in DIES}
        out["control_increase_K"] = ctl
        out["corners"] = [next(iter(corners[k])) for k in chips]
        out["reported"] = {n: {"wins": {die: wins(n, die) for die in DIES},
                               "field_rmse_K": {die: float(np.mean([rmse(n, k, die) for k in chips])) for die in DIES},
                               "average_rmse_K": {die: float(np.mean([runs[f"{n}/{k}"]["average"][die]["all"]["rmse_K"]
                                                                      ["mean_group_median"] for k in chips]))
                                                  for die in DIES},
                               "noise_K_told": float(np.mean([runs[f"{n}/{k}"]["noise_K"] for k in chips]))}
                           for n in names}
        out["increase_by_corner_K"] = {                     # L130: signed per corner, not only the mean
            f"{p}/{s}": {c: {die: float(np.mean([x for x, k in zip(increase(p, die, s), chips)
                                                 if out["corners"][chips.index(k)] == c]))
                             for die in DIES} for c in sorted(set(out["corners"]))}
            for p in PROFILES[1:] for s in SUPPLIES}
    else:
        checks.update(told_off_noise=False, paired_corners=False, all_corners_drawn=False, parity_g106=False, control_fails=False)
    valid = all(checks.values())
    out = {"valid": valid, "checks": checks, **out}
    out["verdict"] = ("DRY (counts only, no verdict)" if dry else "INCONCLUSIVE" if not valid
                      else "PASS" if out["gated"]["ok"] else "FAIL")
    write_json(out, os.path.join(run, "result.json"))
    print(out["verdict"], checks, out.get("gated", {}).get("bars"))


if __name__ == "__main__":
    main(sys.argv[1], dry="--dry" in sys.argv[2:])
