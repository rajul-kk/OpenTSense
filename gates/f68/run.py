"""F68 run: does the base die's posterior certainty rank sensor layouts on programs never seen before?

Design: registration.md. Two modes:
  gated  the 6 fresh BEEBS programs (capture/runs/f68-v1 of gates/f51), case seed CASE_SEED, out gates/f68/runs/main,
         once only (gates/f68/record/gated must be empty); every pinned input must match.
  dry    F46's 5 programs (spent), F46's seed 89, out given; the built set must equal F46's s2_workload (987199d6...).
Stages: (1) integrity: pins, G109's dyn reader and S2 recipe reproduce G109, plumbing <= PLUMB_K, programs disjoint
from G109's 20, F46's 5 and F51's 5; (2) the S2 test cases of the programs (F46's recipe, one seed), whose contract
(sensors, R, dies, noise, map shape) equals G109's; (3) `layout2.evaluate` with the field model fitted on G109's 12
train programs, then the validity checks. Verdict: INVALID on an integrity or validity failure,
INCONCLUSIVE when the spread precondition fails, else PASS iff every bar holds. Test temperatures are never printed.
Usage (opentsense/): python gates/f68/run.py gated|dry [out dir]
"""
import contextlib
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46 import build_cases as bc  # noqa: E402
from gates.g110.run import _sanitise_json, _write_json_atomic  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench import metrics  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.estimators import Average  # noqa: E402
from opentsense.estimate.field_model import GaussianField  # noqa: E402

spec = importlib.util.spec_from_file_location("layout2", ROOT / "gates/f68/dry/layout2.py")
l2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(l2)

PROGRAMS = ("bubblesort", "ctl-string", "fasta", "sqrt", "levenshtein", "cnt")   # draft.md "Eligibility"
CASE_SEED, LAYOUT_SEED = 6868, 6869   # gated layouts fresh, not dry v2's (seed 268)
MODES = {"gated": {"programs": PROGRAMS, "capture": ROOT / "gates/f51/capture/runs/f68-v1", "seed": CASE_SEED,
                   "layout_seed": LAYOUT_SEED},
         "dry": {"programs": bc.F46_PROGRAMS, "capture": bc.F46_RUN, "seed": bc.SEEDS["workload"],
                 "layout_seed": l2.SEED}}
DRY_SHA = "987199d61d08503e44c5ce60a60423747b659ea39035e590b564d2923bcad2bf"   # F46 cases/v1 s2_workload
SPENT = set(bc.F46_PROGRAMS) | {"bs", "cover", "newlib-log", "qsort", "qurt"}   # F46's and F51's test programs
OUT, RECORD = ROOT / "gates/f68/runs/main", ROOT / "gates/f68/record/gated"
PINS = ROOT / "gates/f68/pins.json"   # every input file -> sha256 (kaggle_bundle.py pins)
PINS_SHA = "044b61f2bec3ad5c208275ed1da9bcc5aada7a32129c597efe63a73cd9498a45"
RANDOM_BAND = (0.45, 0.55)
READ_TOL = 1e-4                    # K; 0.1% of the 0.1 K sensor noise (amendment 1)
F46_S2 = ROOT / "gates/f46/cases/v1/s2_workload.npz"


class Invalid(Exception):
    """An integrity or validity check failed: the record is INVALID with this reason."""


def require(ok, why):
    if not ok:
        raise Invalid(why)


def check_pins(pinned):
    bad = [p for p, h in pinned.items() if manifest.file_sha256(str(ROOT / p)) != h]
    require(not bad, f"inputs differ from the registration: {bad}")


def verdict(res):
    return "INCONCLUSIVE" if not res["precondition"] else "PASS" if res["pass"] else "FAIL"


def build(mode, hashed, g109_s2):
    """S2 test cases of the mode's programs and the recipe's readings deviation from G109's S2 (K), after G109's
    reader, recipe and plumbing checks."""
    m = MODES[mode]
    with contextlib.redirect_stdout(open(os.devnull, "w")):
        require(bc.check_dyn_reader(hashed), "dyn reader")
        g109 = bc.g109_inputs(hashed)
        for p in g109[0]:                      # check_dyn_reader reads these unhashed; record them for the bundle
            bc.dyn_mean(bc.G109_RUN, p, hashed)
        hashed(bc.mc.G84_SPLIT)
        hashed(str(ROOT / "configs/floorplans/hbm3_base.yaml"))   # read unhashed by stacks.s2
        ctx = bc.s2_context(hashed)
        rng = np.random.default_rng(bc.mc.SEED)      # bc.check_reproduces_g109's recipe, with READ_TOL on readings
        powers, P_bins, meta = bc.workload_powers(ctx, *g109[:3], g109[4], rng)
        rebuilt = bc.case_set(ctx, powers, P_bins, meta, rng, [g109[3][x[0]] for x in meta], "x")
        g109_dev = same_set(rebuilt, g109_s2, "G109's S2", skip=("tag",))
    require(max(ctx["plumb"].values()) <= bc.PLUMB_K, f"plumbing above {bc.PLUMB_K} K")
    progs = m["programs"]
    require(len(set(progs)) == len(progs) == (6 if mode == "gated" else 5), "not the registered program count")
    require(not set(progs) & set(g109[0]), "a program is among G109's")
    require(mode == "dry" or not set(progs) & SPENT, "a program is among F46's or F51's")
    dyn = {p: bc.dyn_mean(m["capture"], p, hashed) for p in progs}
    tl = {p: bc.timeline(m["capture"], p, hashed) for p in progs}
    rng = np.random.default_rng(m["seed"])
    powers, P_bins, meta = bc.workload_powers(ctx, progs, dyn, tl, g109[4], rng)
    cs = bc.case_set(ctx, powers, P_bins, meta, rng, "test", "unseen-workload")   # F46's tag, as dry mode compares
    return cs, g109_dev


def same_set(cs, ref, what, skip=()):
    """Every CaseSet key equal to ref's, readings within READ_TOL (float64 sums differ in the last bits across
    machines; T is stored float32); returns the readings' max |difference| in K."""
    require(set(cs.a) == set(ref.a), f"keys differ from {what}")
    for k in sorted(set(ref.a) - set(skip)):
        a, b = np.asarray(cs.a[k]), np.asarray(ref.a[k])
        ok = a.shape == b.shape and (np.abs(a - b).max() <= READ_TOL if k == "readings" else np.array_equal(a, b))
        require(ok, f"{k} differs from {what}")
    return float(np.abs(cs.readings - ref.readings).max())


def check_contract(cs, g):
    for k in ("sensors", "R", "dies"):
        require(np.array_equal(cs.a[k], g.a[k]), f"{k} differs from G109's")
    require(float(cs.noise_K) == float(g.noise_K) and cs.T.shape[1:] == g.T.shape[1:], "noise or map shape differs")
    require(np.isfinite(cs.T).all() and np.isfinite(cs.readings).all(), "non-finite test maps or readings")


def validity(res, g, tr, cs):
    """Validity checks on the evaluation; returns their diagnostics."""
    rows = [r for r in res["rows"] if r["layout"] >= 0]
    D, ny, nx = cs.T.shape[1:]
    for k in l2.KS:
        sites = [tuple(map(tuple, r["sites"])) for r in rows if r["k"] == k]
        require(len(sites) == len(set(sites)) == l2.N_LAYOUTS, f"k {k}: not {l2.N_LAYOUTS} distinct layouts")
        require(all(len(s) == len(set(s)) == k for s in sites), f"k {k}: a layout repeats a site")
        require(all(0 <= y < ny and 0 <= x < nx for s in sites for y, x in s), f"k {k}: site out of bounds")
    require(len(rows) == len(l2.KS) * l2.N_LAYOUTS, "wrong layout row count")
    vals = [r[n] for r in res["rows"] for n in ("peak_err_K", "cert_K")] + list(res["pooled"].values())
    vals += [v for s in res.get("spread", {}).values() for v in s.values()]
    require(np.isfinite(vals).all(), "non-finite output")
    lo, hi = RANDOM_BAND
    require(lo <= res["pooled"]["random"] <= hi, "random control outside its band")
    med = [np.median([r["cert_K"] for r in rows if r["k"] == k]) for k in l2.KS]
    require(all(a > b for a, b in zip(med, med[1:])), "median certainty does not fall with k")
    b = int(np.flatnonzero(cs.dies == "base")[0])
    gf = GaussianField(energy=0.9999).fit(g.T[tr].reshape(len(tr), -1))
    S = (cs.sensors[:, 0] * ny + cs.sensors[:, 1]) * nx + cs.sensors[:, 2]
    s0 = gf.posterior(S, np.zeros(len(S)), float(cs.noise_K)).std
    s1 = gf.posterior(S, cs.readings[:1].astype(np.float64)[0], float(cs.noise_K)).std
    require(np.array_equal(s0, s1), "certainty depends on the readings")
    avg = Average().fit(g, tr).predict(cs.public(np.arange(cs.N)))["T"]
    m = metrics.per_case(cs.T.astype(np.float64), avg, float(cs.cell_um))["peak_err_K"][:, b]
    avg_pk = float(np.mean([np.median(m[cs.group == x]) for x in np.unique(cs.group)]))
    require(res["reference"]["g109_8"] < avg_pk, "field model does not beat Average")
    return {"average_peak_err_K": avg_pk, "median_cert_K": dict(zip(map(str, l2.KS), map(float, med))),
            "per_program_peak_err_K": {"g109_8": res["rows"][0]["peak_err_prog_K"], "k0": res["rows"][1]["peak_err_prog_K"]}}


def main(mode, out=None):
    t0 = time.time()
    out = Path(out) if out else OUT
    if mode == "gated":
        for d in (out, RECORD):
            if d.exists() and any(d.iterdir()):
                sys.exit(f"{d} is not empty: F68 runs once")
    out.mkdir(parents=True, exist_ok=True)
    sha, pinned = {}, {}

    def hashed(path):
        rel, h = Path(path).resolve().relative_to(ROOT).as_posix(), manifest.file_sha256(path)
        require(mode == "dry" or pinned.get(rel) == h, f"{rel} unpinned or changed at read")
        sha[rel] = h
        return path

    result = {"gate": "F68", "mode": mode, "verdict": "INVALID", "reason": None}
    try:
        if mode == "gated":
            require(PINS_SHA is not None and manifest.file_sha256(str(PINS)) == PINS_SHA, "pins not registered")
            pinned.update(json.loads(PINS.read_text(encoding="utf-8")))
            check_pins(pinned)
        g = CaseSet.load(str(hashed(str(ROOT / "gates/g109/runs/gated/s2.npz"))))
        cs, result["g109_readings_dev_K"] = build(mode, hashed, g)
        check_contract(cs, g)
        result["cases_sha256"] = cs.sha256()
        if mode == "dry":
            ref = CaseSet.load(str(hashed(str(F46_S2))))
            require(ref.sha256() == DRY_SHA, "F46's s2_workload is not the recorded one")
            result["f46_readings_dev_K"] = same_set(cs, ref, "F46's s2_workload")
        tr = g.idx("train")
        require(len(np.unique(g.group[tr])) == 12, "G109 train is not 12 programs")
        res = l2.evaluate(g, tr, cs, np.arange(cs.N), MODES[mode]["layout_seed"])
        diag = validity(res, g, tr, cs)
        if mode == "gated":
            check_pins(pinned)                 # before any score enters the record
        result.update(res, diagnostics=diag, verdict=verdict(res))
    except (SystemExit, Exception) as e:      # bc's checks exit; a crash after the test read is INVALID too
        result["reason"] = str(e.code) if isinstance(e, SystemExit) else str(e) if isinstance(e, Invalid) else repr(e)
    result["inputs_sha256"] = dict(sorted(sha.items()))
    result["wall_s"] = round(time.time() - t0, 1)
    _write_json_atomic(_sanitise_json(result), out / "result.json")
    if mode == "gated":
        RECORD.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out / "result.json", RECORD / "result.json")
    if "pooled" in result:
        l2.report(result)
    print("verdict", result["verdict"], result["reason"] or "", json.dumps(result.get("bars", {})))
    return 1 if result["verdict"] == "INVALID" else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
