"""F49 sealed run (registration.md): do G110's estimators stay usable on S2's DRAM dies with real DRAM traffic?

One command, one look at the test programs:
1. per-window, per-bank DRAM energy for all 20 programs (`dry/banks.py compute`, G81f's chain at G109's TT clock);
   train/cal first; pre-seal checks (stop before any test program): their energies equal `dry/banks-v3` bit for
   bit, and the seeded S2 rebuild equals G109's pinned S2 set;
2. test programs' energies (control: G81f reproduced at 1 GHz, else INCONCLUSIVE), the `real` S2 set;
3. G110's sealed scoring (`g110/run.py::_score_seen`) of `seeded` and `real`: fit on train, score test (control:
   all 4 test programs scored, every gated value finite).
Gate metric per DRAM die d0-d7: ridge_map's mean over the 4 test programs of each program's median per-case error.
Usage: python gates/f49/run.py [out dir]      (default gates/f49/runs/gated)
"""
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
import make_cases  # G84/G109's builder

from gates.f49.dry import banks
from gates.g110 import run as g110
from opentsense import manifest
from opentsense.bench.cases import CaseSet

TT = ROOT / "gates/g81b/runs/g109-ibex-tt"
DRY_BANKS = ROOT / "gates/f49/dry/banks-v3"
SPLIT = ROOT / "gates/g84/dry/cases.json"
G109_S2_SHA = "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32"
NAMES = ("average", "field_model", "bayes_ref", "ridge_map")
DRAM_DIES = tuple(f"d{k}" for k in range(8))
BARS = {"peak_err_K": 0.5, "pow_rel": 0.35}      # owner, 27 Nov: ridge_map, every DRAM die
GATE_EST = "ridge_map"
S2_W, W_TOL = 1.5, 0.05


def test_score(per, groups, dies):
    """{die: {metric: mean over groups of the group median}} for one estimator's per-case metrics."""
    return {d: {k: float(np.mean(list(g110.group_medians(per[k][:, i], groups).values()))) for k in BARS}
            for i, d in enumerate(dies)}


def complete(per, groups, dies, test):
    """True if the scored groups are exactly the pinned test programs and every gated per-case value is finite
    (G110's group medians drop non-finite cases and empty groups silently)."""
    idx = [dies.index(d) for d in DRAM_DIES]
    return sorted(set(groups.tolist())) == sorted(test) and all(np.isfinite(per[k][:, idx]).all() for k in BARS)


def verdict(controls, gate):
    """PASS if every control holds and ridge_map meets both bars on every DRAM die; INCONCLUSIVE on a failed control
    or a non-finite score; FAIL otherwise."""
    vals = [gate[d][k] for d in DRAM_DIES for k in BARS] if gate else [np.nan]
    if not all(controls.values()) or not np.all(np.isfinite(vals)):
        return "INCONCLUSIVE"
    return "PASS" if all(gate[d][k] <= BARS[k] for d in DRAM_DIES for k in BARS) else "FAIL"


def replay_equal(new_dir, dry_dir, progs):
    """True if every train/cal program's arrays equal the dry's bit for bit."""
    for p in progs:
        a, b = np.load(new_dir / f"{p}.npz"), np.load(dry_dir / f"{p}.npz")
        if sorted(a.files) != sorted(b.files) or not all(np.array_equal(a[k], b[k]) for k in a.files):
            return False
    return True


def program_dram_w(cs, rows):
    """{program: mean over its cases and the DRAM dies of a die's power (W)} over case rows `rows`."""
    core = [i for i, d in enumerate(cs.dies) if str(d) in DRAM_DIES]
    P, g = cs.P.astype(float)[rows][:, core], cs.group[rows]
    return {str(p): float(P[g == p].sum(-1).mean()) for p in sorted(set(g.tolist()))}


def train_median_dram_w(cs):
    return float(np.median(list(program_dram_w(cs, cs.idx("train")).values())))


def build(out, arm, dram_dir):
    """Always rebuilt (about 30 s), never resumed: a case set left by a crash is not trusted."""
    npz = out / f"s2_{arm}.npz"
    spec = dataclasses.replace(make_cases.spec_v2(str(TT), "s2"), dram_dir=str(dram_dir) if dram_dir else None)
    make_cases.main(str(npz), spec)
    return CaseSet.load(npz)


def write_result(out, res):
    rec = out / "result.json"
    tmp = rec.with_suffix(".tmp")
    tmp.write_text(json.dumps(g110._sanitise_json(res), indent=1), encoding="utf-8")
    os.replace(tmp, rec)
    manifest.write(str(out / "manifest.json"), {"script": "gates/f49/run.py", "estimators": list(NAMES),
                                                "bars": BARS, "verdict": res["gate"]["verdict"]})
    print("verdict", res["gate"]["verdict"], "controls", res["controls"], flush=True)


def main(out_arg=None):
    out = Path(out_arg or ROOT / "gates/f49/runs/gated")
    if (out / "result.json").exists():
        sys.exit(f"{out / 'result.json'} exists: a registered gate is run once")
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    trcal = sorted(set(by["train"]) | set(by["cal"]))
    test = sorted(by["test"])

    # pre-seal checks: train/cal only; a failure stops here, before any test program is touched
    banks.compute(out / "banks", trcal)
    if not replay_equal(out / "banks", DRY_BANKS, trcal):
        sys.exit("pre-seal: train/cal energies differ from dry/banks-v3; no test program touched")
    seeded = build(out, "seeded", None)
    if seeded.sha256() != G109_S2_SHA:
        sys.exit("pre-seal: seeded rebuild differs from G109's S2; no test program touched")

    # sealed from here: test programs' energies, the real arm, scoring
    res = {"pre_seal": {"trcal_equal_dry_banks_v3": True, "seeded_equals_g109_s2": True}, "arms": {}}
    try:
        banks.compute(out / "banks", test)
        reproduced = True
    except RuntimeError as e:                           # banks.program raises when G81f is not reproduced
        reproduced, res["control_error"] = False, str(e)
    res["controls"] = {"g81f_reproduced_test_programs": reproduced}
    if not reproduced:
        res["gate"] = {"estimator": GATE_EST, "bars": BARS, "per_die": None, "verdict": verdict(res["controls"], None)}
        write_result(out, res)
        return
    infos = {p: json.loads((out / "banks" / f"{p}.json").read_text(encoding="utf-8")) for p in trcal + test}
    real = build(out, "real", out / "banks")
    res["sanity_by_construction"] = {"train_median_dram_die_W": {"seeded": train_median_dram_w(seeded),
                                                                 "real": train_median_dram_w(real)}}
    res["case_sets"] = {"seeded": seeded.sha256(), "real": real.sha256()}
    for arm, cs in (("seeded", seeded), ("real", real)):
        meta, per, groups, dies = g110._score_seen(cs, NAMES, "test")
        res["arms"][arm] = {"scores": {n: test_score(per[n], groups, dies) for n in NAMES},
                            "test_programs": sorted(set(groups.tolist())), "estimators": meta["estimators"]}
        if arm == "real":
            res["controls"]["gate_scores_complete"] = complete(per[GATE_EST], groups, dies, test)
    gate = res["arms"]["real"]["scores"][GATE_EST]
    res["gate"] = {"estimator": GATE_EST, "bars": BARS, "per_die": {d: gate[d] for d in DRAM_DIES},
                   "verdict": verdict(res["controls"], gate)}
    sd = res["arms"]["seeded"]["scores"]
    res["reported"] = {
        "ratio_real_over_seeded": {n: {d: {k: res["arms"]["real"]["scores"][n][d][k] / sd[n][d][k] for k in BARS}
                                       for d in DRAM_DIES} for n in NAMES},
        "test_program_dram_die_W": program_dram_w(real, real.idx("test")),
        "backlog_energy_share_max": {p: max(infos[p]["backlog_energy_share"]) for p in test},
    }
    res["wall_s"] = round(time.time() - t0)
    write_result(out, res)


if __name__ == "__main__":
    main(*sys.argv[1:])
