"""F63 dry: open-loop headroom on G71's buried die = raw-sensor margin - estimator margin (K), each
margin the 90th percentile over cal cases of (true peak - readout). Train+cal only.
Usage (opentsense/): python gates/f63/dry/headroom.py
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
import sys  # noqa: E402

sys.path.insert(0, str(ROOT))
from opentsense import manifest  # noqa: E402
from opentsense.bench import learned  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402

CASES = ROOT / "gates/g109/runs/gated/g71.npz"
OUT = Path(__file__).resolve().parent / "out" / "headroom.json"
LEVEL = 0.90


def train_cal(path):
    z = np.load(path)
    keep = np.flatnonzero(z["split"] != "test")
    a = {k: (z[k][keep] if z[k].ndim and z[k].shape[0] == len(z["split"]) and k != "R" else z[k]) for k in z.files}
    cs = CaseSet(a)
    assert not (cs.split == "test").any()
    return cs


def margin(gap):
    return float(np.quantile(gap, LEVEL))


def main():
    cs = train_cal(CASES)
    b = int(np.flatnonzero(cs.buried)[0])
    tr, ca = cs.idx("train"), cs.idx("cal")
    est = learned.REGISTRY["ridge_map"]()
    est.fit(cs, tr)
    T_hat = est.predict(cs.public(ca))["T"]
    true_pk = cs.T[ca][:, b].max((1, 2))
    est_pk = T_hat[:, b].max((1, 2))
    bur = cs.sensors[:, 0] == b
    raw_pk = cs.readings[ca][:, bur].max(1)
    gap_e, gap_r = true_pk - est_pk, true_pk - raw_pk
    g = cs.group[ca]
    per = {str(x): {"est_margin_K": margin(gap_e[g == x]), "raw_margin_K": margin(gap_r[g == x]),
                    "true_peak_rise_K": [float(true_pk[g == x].min()), float(true_pk[g == x].max())]}
           for x in np.unique(g)}
    res = {"cases": str(CASES.relative_to(ROOT).as_posix()), "cases_sha256": manifest.file_sha256(str(CASES)),
           "buried_die": b, "buried_sensors": int(bur.sum()), "n_cal": int(len(ca)), "level": LEVEL,
           "est_margin_K": margin(gap_e), "raw_margin_K": margin(gap_r), "headroom_K": margin(gap_r) - margin(gap_e),
           "est_abs_err_median_K": float(np.median(np.abs(gap_e))),
           "true_peak_rise_K": [float(true_pk.min()), float(np.median(true_pk)), float(true_pk.max())],
           "per_group": per}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "per_group"}, indent=1))
    for x, v in per.items():
        print(f"  {x:16} est {v['est_margin_K']:+.3f}  raw {v['raw_margin_K']:+.3f}  peak {v['true_peak_rise_K']}")


if __name__ == "__main__":
    main()
