"""F53: G106's harness with power-correlated dynamic droop added to the core-supply squeeze (registration.md).

squeeze_mV = static + A * VDD * eta * p, per case and sensor:
  static G106's core_g97 squeeze (gates/g106/run.py squeeze_mV); 0 outside G71's active block
  A      peak droop as a fraction of VDD (0.7 V)
  eta    share of the ring's gate window spent in droop, Uniform(0, 2 * eta_bar) per reading, independent per sensor
  p      the sensor's bin power (G84's P, 10 x 10 bins of 6 x 6 cells) over its die's largest bin power over the
         train split, so a low-power case droops less than a peak case
Only sensors inside the block droop (2 of 16, one per die), as in G106.
Arms: regulated (no squeeze), static (A = 0), the sweep eta_bar x A (gated arm A 0.10 / eta_bar 0.005, can-fail arm
A 0.20 / eta_bar 0.05), each with the told noise inflated (read_circuit's own) and fixed at the chip's regulated
told noise; floor: the gated arm with a second droop seed. Parity: the regulated profile on G106's chips 21-30 at
G106's salt 106. Each run keeps the full comparison (interval, resamples) and the field model's signed mean error
per die over the test cases.

Usage (repo root): python gates/f53/run.py <out dir> <first chip> <last chip>
  gated: runs/main 31 40; dry: dry/run_v2 1 5
"""
import importlib.util
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import readings  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.estimators import FieldModel  # noqa: E402
from opentsense.bench.score import score  # noqa: E402
from opentsense.estimate.field_model import GaussianField  # noqa: E402

_spec = importlib.util.spec_from_file_location("g106run", os.path.join(ROOT, "gates", "g106", "run.py"))
g106 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g106)

VDD_MV = 700.0
SALT = 153
ETAS = (0.005, 0.02, 0.05)
AS = (0.01, 0.02, 0.05, 0.10, 0.20)
GATED, CANFAIL = (0.10, 0.005), (0.20, 0.05)       # (A, eta_bar)
PARITY_CHIPS, PARITY_SALT = list(range(21, 31)), 106


def power_share(cs):
    """(N, m) each sensor's bin power over its die's largest bin power in the train split."""
    P = np.asarray(cs.a["P"], float)
    nb = int(round(np.sqrt(P.shape[2])))
    ny = cs.T.shape[2]
    s, tr = cs.sensors, cs.idx("train")
    b = (s[:, 1] * nb // ny) * nb + s[:, 2] * nb // ny
    return np.stack([P[:, d, k] / P[tr, d, :].max() for d, k in zip(s[:, 0], b)], 1)


def droop(static, inside, p, A, eta_bar, rng):
    return static + inside * A * VDD_MV * rng.uniform(0.0, 2.0 * eta_bar, static.shape) * p


def droop_rng(chip, A, eta_bar, seed=1):
    return np.random.default_rng([SALT, chip, int(round(A * 1e4)), int(round(eta_bar * 1e6)), seed])


OWN = ("gates/f53/run.py", "gates/f53/evaluate.py", "gates/f53/registration.md")


def inputs(cs):
    """sha256 of every input: G106's (its files plus every loaded opentsense module) and F53's own files."""
    h = g106.inputs(cs)
    h.update({p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
              for p in OWN})
    return h


def run_one(cs, gf, prof, chip, sq, salt, told=None):
    c, corner = readings.read_circuit(cs, "asap7_ring", prof, chip, salt, sq)
    if told is not None:
        c = CaseSet({**c.a, "noise_K": told})
    fm = FieldModel(gf=gf)
    r, _ = score(c, ["average", "field_model"], estimators={"field_model": fm})
    te = c.idx("test")
    err = fm.predict(c.public(te))["T"] - c.T[te]
    cmp_ = r["comparisons"]["field_model - average"]
    return {"corner": corner, "noise_K": float(c.noise_K), "n_boot": cmp_["top"]["rmse_K"]["n_boot"],
            "field_model": r["estimators"]["field_model"]["summary"], "average": r["estimators"]["average"]["summary"],
            "vs_average": cmp_, "field_bias_K": {str(d): float(err[:, i].mean()) for i, d in enumerate(c.dies)}}


def main(out, first, last):
    chips = list(range(int(first), int(last) + 1))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "attempt"), "x") as f:      # one attempt per directory: refuses an existing run
        f.write(f"chips {first}-{last}\n")
    cases = os.path.join(out, "cases.npz")
    if not os.path.exists(cases):
        tmp = os.path.abspath(os.path.join(out, "cases.tmp.npz"))
        subprocess.run([sys.executable, os.path.join(ROOT, "gates", "g84", "make_cases.py"), tmp], check=True, cwd=ROOT)
        os.replace(tmp, cases)
        os.replace(tmp[:-4] + ".json", os.path.join(out, "cases.json"))
    cs = CaseSet.load(cases)
    if cs.sha256() != g106.G84_SHA:
        manifest.write_json({"case_set_sha256": cs.sha256(), "runs": {}}, os.path.join(out, "scores.json"))
        raise SystemExit(f"case set {cs.sha256()} is not G84's: INCONCLUSIVE before scoring")
    hashes = inputs(cs)
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F53", "inputs_sha256": hashes})
    static, _, _, inside = g106.squeeze_mV(cs)
    p = power_share(cs)
    tr, te = cs.idx("train"), cs.idx("test")
    gf = GaussianField(energy=FieldModel().energy).fit(cs.T[tr].reshape(len(tr), -1))
    prof = g106.profiles()["asap7_ring"]
    res = {"case_set_sha256": cs.sha256(), "chips": chips, "salt": SALT, "vdd_mV": VDD_MV,
           "p_inside_test": {"mean": float(p[te][:, inside].mean()), "max": float(p[te][:, inside].max())},
           "gated": list(GATED), "canfail": list(CANFAIL), "runs": {}, "droop_mV": {}}
    for chip in PARITY_CHIPS:
        res["runs"][f"parity_regulated/{chip}"] = run_one(cs, gf, prof, chip, None, PARITY_SALT)
    for chip in chips:
        res["runs"][f"regulated/{chip}"] = run_one(cs, gf, prof, chip, None, SALT)
        res["runs"][f"static/{chip}"] = run_one(cs, gf, prof, chip, static, SALT)
    told = {chip: res["runs"][f"regulated/{chip}"]["noise_K"] for chip in chips}
    for eta_bar in ETAS:
        for A in AS:
            arm = f"eta{eta_bar:g}/A{A:g}"
            dm = []
            for chip in chips:
                sq = droop(static, inside, p, A, eta_bar, droop_rng(chip, A, eta_bar))
                dm.append(sq[te][:, inside])
                res["runs"][f"{arm}/inflated/{chip}"] = run_one(cs, gf, prof, chip, sq, SALT)
                res["runs"][f"{arm}/fixed/{chip}"] = run_one(cs, gf, prof, chip, sq, SALT, told[chip])
            dm = np.concatenate(dm)
            res["droop_mV"][arm] = {"mean": float(dm.mean()), "p90": float(np.quantile(dm, 0.9)), "max": float(dm.max())}
            print(arm, "done", flush=True)
    A, eta_bar = GATED
    for chip in chips:
        sq = droop(static, inside, p, A, eta_bar, droop_rng(chip, A, eta_bar, seed=2))
        res["runs"][f"floor_seed2/inflated/{chip}"] = run_one(cs, gf, prof, chip, sq, SALT)
    now = inputs(cs)                                        # may add modules imported during the run
    if any(now.get(p) != h for p, h in hashes.items()):
        raise SystemExit("code changed during the run; the scores are not recorded")
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F53", "inputs_sha256": now})
    manifest.write_json(res, os.path.join(out, "scores.json"))


if __name__ == "__main__":
    main(*sys.argv[1:4])
