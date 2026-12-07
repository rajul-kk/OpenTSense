"""F57 gated run (registration.md): G110's estimators fitted on G109's g71 train split, then scored on F46's IHP
SG13G2 case set (g71_ihp) with G110's unseen-design scorer; G110's cva6 scored with the same fits as an in-run parity
check. Writes <out>/scores.json and <out>/per_case.npz; evaluate.py scores them.

`--dry-check` scores G110's cva6 case set in g71_ihp's place (runner check only; g71_ihp is never read then).

Usage (repo root): python gates/f57/run.py <out dir> [--dry-check]
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g110 import run as g110  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

G71, CVA6, IHP = "gates/g109/runs/gated/g71.npz", "gates/g109/runs/amend/cva6.npz", "gates/f46/cases/v1/g71_ihp.npz"
IHP_SHA = "faf64765b7d55cb55bb0c7363ba8fb1283d185bdf9b7a25a128566c834d46042"   # CaseSet.sha256, F46's g71_ihp.json
OWN = ("gates/f57/run.py", "gates/f57/evaluate.py", "gates/f57/registration.md", "gates/g110/run.py",
       "gates/g110/record/gated/result.json", G71, CVA6, IHP)
PEAK_HAT = ("ridge_map", "field_model")             # for the non-coincidence check


def inputs(dry_check=False):
    """sha256 of F57's files, the case sets and every loaded repo module (a dry check never reads g71_ihp)."""
    own = set(OWN) - ({IHP} if dry_check else set())
    mods = {os.path.relpath(m.__file__, ROOT).replace(os.sep, "/") for m in list(sys.modules.values())
            if getattr(m, "__file__", None) and os.path.abspath(m.__file__).startswith(ROOT + os.sep)}
    return {p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
            for p in sorted(mods | own)}


def numbers(x, pre=""):
    """{dotted key: float} for every number in a nested summary."""
    if isinstance(x, dict):
        return {k: v for kk, vv in x.items() for k, v in numbers(vv, f"{pre}{kk}.").items()}
    return {pre[:-1]: float(x)} if isinstance(x, (int, float)) and not isinstance(x, bool) else {}


def score(cs, fitted):
    """G110's unseen-design scorer on every case, plus ridge_map's and field_model's predicted peaks."""
    meta, per, groups, dies = g110._score_cva6(cs, fitted, g110.FULL_ESTS)
    pub = cs.public(np.arange(cs.N))
    hat = {n: fitted[n].predict(pub)["T"].reshape(cs.N, len(cs.dies), -1).max(-1) for n in PEAK_HAT}
    return meta, per, groups, dies, hat


def main(out, dry_check=False):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    try:
        os.mkdir(out)                             # reserves the attempt: one per directory, even if it fails later
    except FileExistsError:
        raise SystemExit(f"{out} exists: one attempt per directory")
    t0 = time.time()
    start = inputs(dry_check)
    if None in start.values():
        raise SystemExit(f"missing inputs: {[p for p, v in start.items() if v is None]}")
    target = CVA6 if dry_check else IHP
    cs = {p: CaseSet.load(os.path.join(ROOT, p)) for p in dict.fromkeys((G71, CVA6, target))}
    want = {G71: g110.PINNED_SHAS[G71], CVA6: g110.PINNED_SHAS[CVA6], IHP: IHP_SHA}
    shas = {p: c.sha256() for p, c in cs.items()}
    if any(shas[p] != want[p] for p in shas):
        raise SystemExit(f"case set content sha256 differs from its pin: {shas}")
    _, _, _, _, fitted = g110._score_seen(cs[G71], g110.FULL_ESTS, return_fitted=True)
    n_train = int(len(cs[G71].idx("train")))
    rec = json.load(open(os.path.join(ROOT, "gates/g110/record/gated/result.json")))["extensions"]["cva6"]["estimators"]
    cmeta = g110._score_cva6(cs[CVA6], fitted, g110.FULL_ESTS)[0]
    parity = {}                                   # every estimator, identical numeric keys, else inf
    for n in sorted(set(rec) | set(cmeta["estimators"])):
        a = numbers(rec.get(n, {}).get("summary", {}))
        b = numbers(cmeta["estimators"].get(n, {}).get("summary", {}))
        parity[n] = max(abs(a[k] - b[k]) for k in a) if a and set(a) == set(b) else float("inf")
    meta, per, groups, dies, hat = score(cs[target], fitted)
    c = cs[target]
    bot = list(c.dies).index("bot")
    active = ~np.isin(c.group, ("ihp_k4",))
    pnorm = float(np.linalg.norm(c.P[active][:, bot], axis=-1).min())
    meta["case_set"].update(tag=sorted({str(t) for t in c.tag}), corner="TT",
                            source_path=target, design="ibex on IHP SG13G2 (F46, G75)" if not dry_check else "cva6")
    arrays = {f"{n}/{k}": v for n, m in per.items() for k, v in m.items()}
    arrays.update({f"{n}/peak_hat": v for n, v in hat.items()}, _groups=np.asarray(groups), _dies=np.asarray(dies),
                  _split=np.asarray(c.split), _tag=np.asarray(c.tag), _buried=np.asarray(c.buried))
    end = inputs(dry_check)
    if end != start:
        raise SystemExit("inputs changed during the run (or a module loaded late); nothing recorded")
    np.savez_compressed(os.path.join(out, "per_case.npz"), **arrays)
    res = {"gate": "F57", "dry_check": dry_check, "target": target, "case_sha256": shas, "n_train": n_train,
           "cva6_parity_max_abs_diff": parity, "scored": g110._sanitise_json(meta),
           "noise_K": float(c.noise_K), "min_true_power_norm_bot_active": pnorm, "sensors": int(len(c.sensors)),
           "sensors_equal_g71": bool(np.array_equal(c.sensors, cs[G71].sensors)),
           "inputs_sha256_start": start, "inputs_sha256_end": end, "wall_s": round(time.time() - t0, 1)}
    manifest.write_json(res, os.path.join(out, "scores.json"))
    print("done", res["wall_s"], "s; cva6 parity", max(parity.values()), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], "--dry-check" in sys.argv[2:])
