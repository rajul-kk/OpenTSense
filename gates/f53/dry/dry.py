"""F53 dry run: G106's harness with power-correlated dynamic droop added to the core-supply squeeze (../draft.md).

squeeze_mV = static (G106's core_g97 squeeze) + A * VDD * eta * p, per case and sensor:
  A      peak droop as a fraction of VDD (arms below)
  eta    share of the ring's gate window spent in droop, Uniform(0, 2 * eta_bar) per reading (ASSUMED eta_bar)
  p      the sensor's bin power over the die's maximum bin power in that case (G84's P, 10 x 10 bins of 6 x 6 cells)
Sensors outside G71's active block get static only (G106's squeeze there is 0).
Noise floor: the A = 0.05 arm with a second droop seed. Each arm is scored with the told noise inflated (read_circuit's own) and fixed at the regulated profile's.

Usage (repo root): python gates/f53/dry/dry.py <out dir> <first chip> <last chip> [eta_bar ...]
"""
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import readings  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.estimators import FieldModel  # noqa: E402
from opentsense.bench.score import score  # noqa: E402
from opentsense.estimate.field_model import GaussianField  # noqa: E402

spec = importlib.util.spec_from_file_location("g106run", os.path.join(ROOT, "gates", "g106", "run.py"))
g106 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g106)

VDD_MV = 700.0
SALT = 153
ARMS_A = (0.0, 0.01, 0.02, 0.05, 0.10, 0.20)


def power_share(cs):
    """(N, m) each sensor's bin power over its die's maximum bin power in that case."""
    P = np.asarray(cs.a["P"], float)
    nb = int(round(np.sqrt(P.shape[2])))
    ny = cs.T.shape[2]
    s = cs.sensors
    b = (s[:, 1] * nb // ny) * nb + s[:, 2] * nb // ny
    return np.stack([P[:, d, k] / P[:, d, :].max(1) for d, k in zip(s[:, 0], b)], 1)


def droop(static, inside, p, A, eta_bar, rng):
    eta = rng.uniform(0.0, 2.0 * eta_bar, static.shape)
    return static + inside * A * VDD_MV * eta * p


def run_one(cs, gf, prof, chip, sq, salt, told=None):
    c, corner = readings.read_circuit(cs, "asap7_ring", prof, chip, salt, sq)
    if told is not None:
        c = CaseSet({**c.a, "noise_K": told})
    r, _ = score(c, ["average", "field_model"], estimators={"field_model": FieldModel(gf=gf)})
    cmp_ = r["comparisons"]["field_model - average"]
    return {"corner": corner, "noise_K": float(c.noise_K), "field_model": r["estimators"]["field_model"]["summary"],
            "average": r["estimators"]["average"]["summary"],
            "beats": {d: bool(cmp_[d]["rmse_K"]["ci95"][1] < 0) for d in ("top", "bot")}}


def main(out, first, last, *etas):
    etas = [float(e) for e in etas] or [0.005]
    chips = list(range(int(first), int(last) + 1))
    os.makedirs(out, exist_ok=True)
    cs = CaseSet.load(os.path.join(ROOT, "gates", "g106", "dry", "profiles", "cases.npz"))
    if cs.sha256() != g106.G84_SHA:
        raise SystemExit("case set is not G84's")
    static, _, _, inside = g106.squeeze_mV(cs)
    p = power_share(cs)
    tr = cs.idx("train")
    gf = GaussianField(energy=FieldModel().energy).fit(cs.T[tr].reshape(len(tr), -1))
    prof = g106.profiles()["asap7_ring"]
    res = {"chips": chips, "salt": SALT, "vdd_mV": VDD_MV, "p_inside": p[:, inside].mean(0).tolist(), "runs": {}}
    for chip in chips:
        res["runs"][f"regulated/{chip}"] = run_one(cs, gf, prof, chip, None, SALT)
    told_reg = {chip: res["runs"][f"regulated/{chip}"]["noise_K"] for chip in chips}
    for eta_bar in etas:
        for A in ARMS_A:
            for chip in chips:
                rng = np.random.default_rng([SALT, chip, int(A * 1e4), int(eta_bar * 1e6)])
                sq = droop(static, inside, p, A, eta_bar, rng)
                key = f"eta{eta_bar}/A{A}/{chip}"
                d = sq[:, inside]
                res["runs"][key] = {"inflated": run_one(cs, gf, prof, chip, sq, SALT),
                                    "fixed": run_one(cs, gf, prof, chip, sq, SALT, told_reg[chip]),
                                    "droop_inside_mV": {"mean": float(d.mean()), "p90": float(np.quantile(d, 0.9)),
                                                        "max": float(d.max())}}
            print(f"eta {eta_bar} A {A} done", flush=True)
        for chip in chips:          # noise floor: the A = 0.05 arm again with a second droop seed (same corner, read noise)
            rng = np.random.default_rng([SALT, chip, 500, int(eta_bar * 1e6), 2])
            res["runs"][f"eta{eta_bar}/A0.05_seed2/{chip}"] = {"inflated": run_one(cs, gf, prof, chip,
                                                                droop(static, inside, p, 0.05, eta_bar, rng), SALT)}
    manifest.write_json(res, os.path.join(out, "dry.json"))


if __name__ == "__main__":
    main(*sys.argv[1:])
