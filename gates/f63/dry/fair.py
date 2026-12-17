"""F63 dry: waste = q90(gap) - mean(gap) per readout on four buried-sensor layouts (G109 g71, train+cal).
Usage (opentsense/): python gates/f63/dry/fair.py -> gates/f63/dry/out/fair.json
"""
import json

import numpy as np

import headroom
from opentsense import manifest
from opentsense.bench import learned
from opentsense.bench.cases import CaseSet

SEED = 63
SHIFTED = sorted(((y, x) for y in (0, 20, 40) for x in (0, 20, 40)), key=lambda s: (s[0] - 30) ** 2 + (s[1] - 30) ** 2)[:8]


def relayout(cs, b, sites, resim):
    """Case set whose buried-die sensors are `sites`; other dies keep theirs. resim: readings = T + N(0, noise_K)."""
    keep = np.flatnonzero(cs.sensors[:, 0] != b)
    if not resim:
        old = [tuple(s) for s in cs.sensors[:, 1:].tolist()]
        cols = np.concatenate([keep, [i for i, s in enumerate(old) if cs.sensors[i, 0] == b and s in sites]])
        return CaseSet({**cs.a, "sensors": cs.sensors[cols], "readings": cs.readings[:, cols]})
    new = np.array([[b, y, x] for y, x in sites])
    rng = np.random.default_rng(SEED)
    r = cs.T[:, b][:, new[:, 1], new[:, 2]] + rng.normal(0.0, float(cs.noise_K), (len(cs.T), len(new)))
    return CaseSet({**cs.a, "sensors": np.concatenate([cs.sensors[keep], new]),
                    "readings": np.concatenate([cs.readings[:, keep], r], 1)})


def waste(gap):
    return float(np.quantile(gap, headroom.LEVEL) - gap.mean())


def arm(cs, b):
    tr, ca = cs.idx("train"), cs.idx("cal")
    est = learned.REGISTRY["ridge_map"]()
    est.fit(cs, tr)
    bur = cs.sensors[:, 0] == b
    true_pk = cs.T[ca][:, b].max((1, 2))
    gap_e = true_pk - est.predict(cs.public(ca))["T"][:, b].max((1, 2))
    raw = cs.readings[ca][:, bur].max(1)
    gap_r = true_pk - raw
    a1, a0 = np.polyfit(cs.readings[tr][:, bur].max(1), cs.T[tr][:, b].max((1, 2)), 1)   # affine raw, train fit
    gap_a = true_pk - (a1 * raw + a0)
    top = true_pk >= np.quantile(true_pk, 0.75)                                            # at the limit: top quarter
    g = cs.group[ca]
    out = {"sites": cs.sensors[cs.sensors[:, 0] == b, 1:].tolist(),
           "est_waste_K": waste(gap_e), "raw_waste_K": waste(gap_r), "headroom_K": waste(gap_r) - waste(gap_e),
           "est_gap_mean_K": float(gap_e.mean()), "raw_gap_mean_K": float(gap_r.mean()),
           "raw_gap_K": [float(gap_r.min()), float(gap_r.max())],
           "old_metric_headroom_K": headroom.margin(gap_r) - headroom.margin(gap_e),
           "affine": {"a": float(a1), "b_K": float(a0), "raw_waste_K": waste(gap_a),
                      "headroom_K": waste(gap_a) - waste(gap_e)},
           "at_limit": {"n": int(top.sum()), "est_waste_K": waste(gap_e[top]), "raw_waste_K": waste(gap_r[top]),
                        "headroom_K": waste(gap_r[top]) - waste(gap_e[top])}}
    out["per_group_headroom_K"] = {str(x): waste(gap_r[g == x]) - waste(gap_e[g == x]) for x in np.unique(g)}
    return out


def main():
    cs = headroom.train_cal(headroom.CASES)
    b = int(np.flatnonzero(cs.buried)[0])
    g71 = [tuple(s) for s in cs.sensors[cs.sensors[:, 0] == b, 1:].tolist()]
    arms = {"asis": relayout(cs, b, g71, False), "asis_resim": relayout(cs, b, g71, True),
            "nocentre": relayout(cs, b, [s for s in g71 if s != (30, 30)], False),
            "shifted": relayout(cs, b, SHIFTED, True)}
    res = {"cases": headroom.CASES.relative_to(headroom.ROOT).as_posix(),
           "cases_sha256": manifest.file_sha256(str(headroom.CASES)), "level": headroom.LEVEL, "seed": SEED,
           "arms": {k: arm(v, b) for k, v in arms.items()}}
    a, c = res["arms"]["asis"], res["arms"]["asis_resim"]
    res["resim_control_ok"] = bool(abs(a["est_waste_K"] - c["est_waste_K"]) <= 0.1
                                   and abs(a["raw_waste_K"] - c["raw_waste_K"]) <= 0.1)
    out = headroom.OUT.parent / "fair.json"
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("resim control ok:", res["resim_control_ok"])
    for k, v in res["arms"].items():
        print(f"{k:11} est waste {v['est_waste_K']:.3f}  raw waste {v['raw_waste_K']:.3f}  headroom {v['headroom_K']:+.3f}"
              f"  raw gap mean {v['raw_gap_mean_K']:.2f} [{v['raw_gap_K'][0]:.2f}, {v['raw_gap_K'][1]:.2f}]"
              f"  old-metric {v['old_metric_headroom_K']:+.3f}")
        f, t = v["affine"], v["at_limit"]
        print(f"{'':11} affine raw waste {f['raw_waste_K']:.3f} headroom {f['headroom_K']:+.3f} (a {f['a']:.3f})"
              f" | at limit (n {t['n']}) est {t['est_waste_K']:.3f} raw {t['raw_waste_K']:.3f}"
              f" headroom {t['headroom_K']:+.3f}")


if __name__ == "__main__":
    main()
