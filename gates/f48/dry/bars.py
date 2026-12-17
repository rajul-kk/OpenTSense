"""The two proposed F48 bar contrasts per seed, from arms.py's output.

Usage: python gates/f48/dry/bars.py [gates/f48/dry/out/arms.json] > gates/f48/dry/out/bars.json
"""
import json
import sys

import numpy as np

LEARNED = ("ridge_map", "mlp")


def contrasts(rows):
    """Per (profile, held-out corner): bar 1 = best learned minus field_model under loco; bar 2 = best learned under loco minus under matched; each within a seed."""
    v = {(r["profile"], r["held_out"], r["arm"], r["estimator"], r["seed"]): r["value"] for r in rows if r["tag"] == "all"}
    seeds = sorted({k[4] for k in v})
    out = []
    for prof, h in sorted({(k[0], k[1]) for k in v}):
        best = {a: [min(v[(prof, h, a, e, s)] for e in LEARNED) for s in seeds] for a in ("loco", "matched")}
        b1 = [best["loco"][i] - v[(prof, h, "loco", "field_model", s)] for i, s in enumerate(seeds)]
        b2 = [best["loco"][i] - best["matched"][i] for i in range(len(seeds))]
        out.append({"profile": prof, "held_out": h,
                    **{name: {"per_seed": b, "mean": float(np.mean(b)), "sd": float(np.std(b, ddof=1))}
                       for name, b in (("bar1_learned_minus_field_K", b1), ("bar2_loco_minus_matched_K", b2))}})
    return out


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "gates/f48/dry/out/arms.json"
    with open(path, encoding="utf-8") as f:
        print(json.dumps(contrasts(json.load(f)["rows"]), indent=1))
