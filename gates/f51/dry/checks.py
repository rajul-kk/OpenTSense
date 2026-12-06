"""F51 part (b) dry checks, post hoc (29 Nov, after movement.json): (1) kept programs equal each build's train+cal
programs_by_split; (2) how many displaced pairs cool the old site by less than the 0.1 K sensor noise (argmax flips
between near-tied cells); (3) displacement as a share of the die side; (4) stack-wide die hops once per set and class.
Train and cal cases only; computes no estimator score. Usage (from opentsense/): python gates/f51/dry/checks.py <out.json>
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f51.dry import movement as mv

NOISE_K = 0.1
BUILD_JSON = {"g71": "gates/g109/runs/gated/g71.json", "s2": "gates/g109/runs/gated/s2.json",
              "s2_real": "gates/f49/runs/gated/s2_real.json"}


def traincal_programs(path):
    by = json.loads((ROOT / path).read_text(encoding="utf-8"))["programs_by_split"]
    return sorted(by["train"] + by["cal"])


def main(out):
    res = {"noise_K": NOISE_K, "rows": [], "hops": [], "split_check": {}}
    for name, path in mv.SETS.items():
        d = mv.load_traincal(ROOT / path)
        kept = sorted(set(d["group"].tolist()))
        res["split_check"][name] = kept == traincal_programs(BUILD_JSON[name])
        side_mm = d["T"].shape[-1] * d["cell_um"] / 1000.0
        dies = ["bot"] if name == "g71" else ["base"] + [f"d{k}" for k in range(8)]
        for kind in mv.CLASSES:
            i, j = mv.pairs(d["group"], kind)
            prog = mv.active_program(d["group"], i, j, kind)
            names, counts = np.unique(np.array(d["dies"])[mv.hottest_die(d["T"])[np.unique(j)]], return_counts=True)
            res["hops"].append({"set": name, "class": kind, "die_hop_share": mv.die_hops(d["T"], i, j),
                                "hottest_die_of_end_cases": dict(zip(names.tolist(), counts.tolist()))})
            for die in dies:
                st = mv.pair_stats(d["T"][:, d["dies"].index(die)], i, j, d["cell_um"])
                moved = st["disp_mm"] > 0
                flat = moved & (st["cool_spatial_K"] < NOISE_K)
                res["rows"].append({"set": name, "die": die, "class": kind, "side_mm": side_mm,
                                    "moved_share": float(moved.mean()),
                                    "moved_below_noise_share_of_moved": float(flat.sum() / max(moved.sum(), 1)),
                                    "disp_p90_over_side": mv.aggregate(st["disp_mm"], prog)["p90"] / side_mm})
    Path(out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print("ok", res["split_check"])


if __name__ == "__main__":
    main(sys.argv[1])
