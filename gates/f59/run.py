"""F59 gated run (host side): BSPDN case sets per arm, G107's budget on unseen chips 31-40, G110's estimators.

Before this, `run.sh` captured every arm's PACT operator and the 3D-ICE cross-check in the image (<out>/ops,
<out>/ops/ice_check.json). Here, per arm (gated: no carrier, k 10; reported: k 3, k 30, 50 um carrier):
  plumbing     F59's solver vs the arm's own PACT solve, every die of both stacks
  peak         logic-die nominal peak rise, frontside (G71's fields, G109's S2 capture) vs the arm
  cases        v1-g71 (G107's), v2-g71 and v2-s2 (G110's) through cases.py
  g107         G107's budget on v1-g71: chips 31-40, salt 107, ring_osc, both offset models; the gated arm's placed
               sites must equal the dry record's (dry/score/g107_bspdn.json) before any chip is scored
  g110         G110's full seen-stack estimators on v2-g71 / v2-s2 (test split): summaries, contrasts 1a / 1b / 2
               and the two sanity controls, paired group bootstrap, 10,000 resamples, no floor labels
plus the frontside parity: cases.py's frontside path rebuilds G84's v1 and G110's v2-g71 / v2-s2 case sets, whose
sha256 must equal the parents'. One attempt per directory; the inputs hashed at the start must equal those at the end.

Usage (repo root): python gates/f59/run.py <out dir>         (after: bash gates/f59/run.sh <out dir>)
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f59 import cases, variant  # noqa: E402
from gates.g107.dry import budget  # noqa: E402
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

ARMS = {"gated": {}, "k3": {"k_bspdn": 3.0}, "k30": {"k_bspdn": 30.0}, "carrier50": {"carrier_um": 50.0}}
CHIPS = tuple(range(31, 41))
WHICH = ("v1-g71", "v2-g71", "v2-s2")
PARENT_SHA = {"v1-g71": "f5941ad74a0d62f256c052607607be24985eaaa3c43fffe3fa10514a677f6e7c",
              "v2-g71": "ad8dcd19ded4cfa21715552d078bf68519079b5825dc362fb8096f4a246c390f",
              "v2-s2": "f5e8caf05c9c0cf375e88ddeca572b19cccbd85cad7caa1768a4307955e31c32"}
DRY_G107 = "gates/f59/dry/score/g107_bspdn.json"
FRONT_REF = {"g71": ("gates/g71/runs/main/3d_fields.npz", "s0_bot_pact", "bot"),
             "s2": ("gates/g109/runs/op-s2/ref.npz", "base", "base")}
OWN = ("gates/f59/run.py", "gates/f59/run.sh", "gates/f59/evaluate.py", "gates/f59/registration.md",
       "gates/f59/variant.py", "gates/f59/cases.py", "gates/f59/dry/ice_check.py", DRY_G107,
       "gates/g84/make_cases.py", "gates/g107/dry/budget.py", "gates/g110/run.py", "gates/g93/stacks.py",
       "configs/stacks/g71_3d.yaml", FRONT_REF["g71"][0], FRONT_REF["s2"][0], "gates/f59/case_inputs.json")
CASE_INPUTS = json.load(open(os.path.join(ROOT, "gates", "f59", "case_inputs.json")))["paths"]


def inputs(out):
    """sha256 of F59's inputs: its files, every file the case builds read (case_inputs.json: CPU timelines, TPU maps,
    parent operators), every arm's operator files, the 3D-ICE record and every loaded repo module."""
    mods = {os.path.relpath(m.__file__, ROOT).replace(os.sep, "/") for m in list(sys.modules.values())
            if getattr(m, "__file__", None) and os.path.abspath(m.__file__).startswith(ROOT + os.sep)
            and not os.path.abspath(m.__file__).startswith(os.path.abspath(out) + os.sep)}
    ops = [os.path.join(variant.op_dir(os.path.join(out, "ops"), s, **p), f)
           for p in ARMS.values() for s in ("g71", "s2") for f in ("meta.json", "pact.A.npz", "ref.npz")]
    paths = sorted(mods | set(OWN) | set(CASE_INPUTS)) + [os.path.relpath(p, ROOT).replace(os.sep, "/") for p in ops + [
        os.path.join(out, "ops", "ice_check.json")]]
    return {p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
            for p in paths}


def peak(out, stack, p):
    path, key, die = FRONT_REF[stack]
    front = float(np.load(os.path.join(ROOT, path))[key].max())
    bs = float(np.load(os.path.join(variant.op_dir(os.path.join(out, "ops"), stack, **p), "ref.npz"))[die].max())
    return {"frontside_K": front, "bspdn_K": bs}


def g110_scores(npz, stack):
    """G110's full seen-stack estimators on the test split: summaries on the logic die, contrasts, sanity controls."""
    meta, per, groups, dies = g110._score_seen(CaseSet.load(npz), g110.FULL_ESTS)
    die = g110.PRIMARY_DIE[stack]
    di = dies.index(die)

    def gm(name, metric):
        return g110.group_medians(per[name][metric][:, di], groups)

    def boot(a, b):
        return g110.bootstrap_from_group_medians(a, b, n_boot=g110.N_BOOT, seed=0)
    summary = {n: {m: (v["mean_group_median"] if (v := meta["estimators"][n]["summary"][die]["all"].get(m)) else None)
                   for m in ("peak_err_K", "rmse_K", "pow_rel")} for n in meta["estimators"]}
    return {"die": die, "summary": summary, "contrasts": {
        "1a ridge_map - field_model (peak)": boot(gm("ridge_map", "peak_err_K"), gm("field_model", "peak_err_K")),
        "1b ridge_map - bayes_ref (pow_rel)": boot(gm("ridge_map", "pow_rel"), gm("bayes_ref", "pow_rel")),
        "2 mlp_3seed - ridge_map (peak)": boot(g110.mlp3_group_medians(per, "peak_err_K", di, groups),
                                               gm("ridge_map", "peak_err_K"))},
        "sanity": {"field_model - average (peak)": boot(gm("field_model", "peak_err_K"), gm("average", "peak_err_K")),
                   "ridge_map_a10000 - ridge_map (peak)": boot(gm("ridge_map_a10000", "peak_err_K"),
                                                               gm("ridge_map", "peak_err_K"))}}


def main(out):
    for f in ("scores.json", "manifest.json", "result.json"):
        if os.path.exists(os.path.join(out, f)):
            raise SystemExit(f"{out} already holds a run's output")
    hashes = inputs(out)
    if None in hashes.values():                             # e.g. no registration or no capture: not a gated run
        raise SystemExit(f"missing inputs: {[k for k, v in hashes.items() if v is None]}")
    with open(os.path.join(out, "attempt"), "x") as fh:     # one attempt per directory
        fh.write("F59\n")
    t0 = time.time()
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F59", "inputs_sha256": hashes})
    ops = os.path.join(out, "ops")
    ice = json.load(open(os.path.join(ops, "ice_check.json")))
    g71_ref = json.load(open(os.path.join(variant.op_dir(ops, "g71"), "meta.json")))["ref_sha256"]
    if ice.get("ref_sha256") != g71_ref:
        raise SystemExit("the 3D-ICE record is not this run's gated g71 capture")
    res = {"chips": list(CHIPS), "arms": ARMS, "ice_check": ice, "gated_g71_ref_sha256": g71_ref,
           "frontside_parity": {}, "runs": {}}
    os.makedirs(os.path.join(out, "front"), exist_ok=True)
    for w in WHICH:                                         # control first: a broken path stops before any score
        res["frontside_parity"][w] = cases.build(None, os.path.join(out, "front", f"{w}.npz"), w)["sha256"]
        print("frontside", w, res["frontside_parity"][w] == PARENT_SHA[w], flush=True)
        if res["frontside_parity"][w] != PARENT_SHA[w]:
            raise SystemExit(f"frontside parity failed for {w}; nothing scored")
    dry = json.load(open(os.path.join(ROOT, DRY_G107)))
    for arm, p in ARMS.items():
        d = os.path.join(out, arm)
        os.makedirs(d, exist_ok=True)
        r = {"plumbing_max_dT_K": {s: cases.plumbing(ops, s, **p) for s in ("g71", "s2")},
             "peak": {s: peak(out, s, p) for s in ("g71", "s2")}, "case_sha256": {}}
        for w in WHICH:
            r["case_sha256"][w] = cases.build(ops, os.path.join(d, f"{w}.npz"), w, **p)["sha256"]
        if arm == "gated" and r["case_sha256"]["v1-g71"] != dry["case_set_sha256"]:
            raise SystemExit("the gated v1-g71 case set differs from the dry run's; nothing scored")
        extra = [p_ for p_ in hashes if p_.startswith("gates/f59/") or "/ops/" in p_]
        budget.main(os.path.join(d, "v1-g71.npz"), os.path.join(d, "g107.json"), CHIPS, extra,
                    dry if arm == "gated" else None)
        r["g107"] = json.load(open(os.path.join(d, "g107.json")))
        r["g110"] = {s: g110_scores(os.path.join(d, f"v2-{s}.npz"), s) for s in ("g71", "s2")}
        res["runs"][arm] = r
        print(arm, "done", round(time.time() - t0), "s", flush=True)
    now = inputs(out)
    if now != hashes:                                       # same files, same contents (a new key is a change too)
        raise SystemExit("an input changed during the run; the scores are not recorded")
    res["inputs_sha256_start"], res["inputs_sha256_end"] = hashes, now
    res["wall_s"] = round(time.time() - t0, 1)
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F59", "inputs_sha256": now})
    manifest.write_json(g110._sanitise_json(res), os.path.join(out, "scores.json"))


if __name__ == "__main__":
    main(sys.argv[1])
