"""F69b / F70: linear estimators (trained on G109's S2 train rows) scored on 3D-ICE cal cases, per arm.
Usage (opentsense/): python gates/f69/dry/ice_score.py <arm>[,<arm>...] -> gates/f69/dry/out/ice_score.json
"""
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("leak", os.path.join(HERE, "leak.py"))
lk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lk)
ICE = os.path.join(HERE, "out", "ice")
USES_R = {"bayes_ref"}   # every ice set keeps G109's lid R, so its temperature output is not this arm's physics


def main(arms):
    lin = lk.train_cal(os.path.join(lk.ROOT, lk.LINEAR))
    base_cs = lk.CaseSet.load(os.path.join(ICE, "s2_fixed_cal.npz"))
    rng = np.random.default_rng(lk.SEED)
    res = {}
    for n in lk.ESTS:
        base = lk.score(lin, base_cs, n)
        reps = [lk.score(lin, lk.redraw(base_cs, rng), n) for _ in range(lk.N_REDRAW)]
        keys = ("peak_err_K", "rmse_K") + (("pow_rel",) if "pow_rel" in base else ())
        sd = {k: float(np.std([r[k] for r in reps], ddof=1)) for k in keys}
        res[n] = {"base": base, "noise_sd": sd}
        for arm in arms.split(","):
            cal = lk.CaseSet.load(os.path.join(ICE, f"s2_{arm}_cal.npz"))
            fr = lk.score(lin, cal, n)
            res[n][arm] = {"frozen": fr}
            train = os.path.join(ICE, f"s2_{arm}_train.npz")
            if os.path.exists(train):   # rebuilt only for arms whose frozen result is material (draft)
                res[n][arm]["refit"] = lk.score(lk.CaseSet.load(train), cal, n)
                res[n][arm]["class"] = {k: lk.classify(base[k], sd[k], fr[k], res[n][arm]["refit"][k]) for k in keys}
                if n in USES_R:
                    res[n][arm]["class"].update({k: "unclassed (lid R)" for k in keys if k != "pow_rel"})
            else:
                res[n][arm]["material"] = {k: fr[k] - base[k] > max(0.10 * base[k], 3 * sd[k]) for k in keys}
            print(n, arm, {k: round(base[k], 4) for k in keys}, {a: {k: round(v[k], 4) for k in keys}
                  for a, v in res[n][arm].items() if a in ("frozen", "refit")}, res[n][arm].get("class"), flush=True)
    lk.manifest.write_json({"arms": arms.split(","), "results": res}, os.path.join(HERE, "out", "ice_score.json"))


if __name__ == "__main__":
    main(*sys.argv[1:])
