"""F61: G106's harness with the ASAP7 ring's errors re-derived with BSIM-CMG self-heating on (registration.md).

Profiles (estimate.sensor_circuit.CircuitProfile.ring, G106's readout step 0.25 K and noise 0.1 K, one corner per
chip; all three share the generator 'asap7_ring', so a chip draws the same corner and read noise in every profile):
  off         G106's derive.json (self-heating off)                                     (paired baseline)
  unmodelled  chips self-heat, the reader keeps G106's TT curve (dry/derive/derive_unmodelled.json)
  calibrated  chips self-heat, the reader's TT curve self-heats too (dry/derive/derive_calibrated.json)
  control     can-fail arm: off's errors moved 15 times as far as unmodelled's (every corner worse than off)
unmodelled and control are told off's noise for the chip and supply (a reader unaware of self-heating); off and
calibrated are told their own (read_circuit's total_sigma). Each on the regulated supply and on the core supply at G106's core_g97 squeeze. Scored as G106 (average and field
model, test split, group bootstrap, 10,000 resamples); the field model is fitted once on the train fields.
Parity: 'off' on the regulated supply for G106's chips 21-30 at salt 106 reproduces G106's record.

Usage (repo root): python gates/f61/run.py <out dir> <first chip> <last chip>
  gated: runs/main 41 50; dry: dry/profiles 1 5
"""
import dataclasses
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.bench import readings  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.estimators import FieldModel  # noqa: E402
from opentsense.bench.score import score  # noqa: E402
from opentsense.estimate.field_model import GaussianField  # noqa: E402
from opentsense.estimate.sensor_circuit import CircuitProfile  # noqa: E402

_spec = importlib.util.spec_from_file_location("g106run", os.path.join(ROOT, "gates", "g106", "run.py"))
g106 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g106)

SALT = 161
DERIVES = {"off": g106.DERIVE, "unmodelled": "gates/f61/dry/derive/derive_unmodelled.json",
           "calibrated": "gates/f61/dry/derive/derive_calibrated.json"}
PARITY_CHIPS, PARITY_SALT = list(range(21, 31)), 106


OWN = ("gates/f61/run.py", "gates/f61/evaluate.py", "gates/f61/registration.md", "gates/f61/derive_sh.py",
       "gates/f61/dry/sh.py", "gates/f61/dry/sweep_sh.json", "gates/g106/dry/derive.py", "gates/g106/dry/sweep.json")
C_CONTROL = 15          # control: errors = off + 15 x (unmodelled - off), every corner worse than off (registration)
TOLD_OFF = ("unmodelled", "control")      # readers unaware of self-heating: told the 'off' profile's noise


def inputs(cs):
    """sha256 of every input: G106's (its files and every loaded opentsense module), the derives and F61's files."""
    h = g106.inputs(cs)
    h.update({p: manifest.file_sha256(os.path.join(ROOT, p)) if os.path.exists(os.path.join(ROOT, p)) else None
              for p in sorted(set(OWN) | set(DERIVES.values()))})
    return h


def amplified(off, unm, c):
    """off's profile with its errors moved c times as far as unmodelled's: off + c x (unmodelled - off)."""
    if off.temps_C != unm.temps_C:
        raise SystemExit("profiles on different temperature grids")
    return dataclasses.replace(
        off, error_K={k: tuple(o + c * (u - o) for o, u in zip(off.error_K[k], unm.error_K[k])) for k in off.error_K},
        droop_K_per_mV={k: off.droop_K_per_mV[k] + c * (unm.droop_K_per_mV[k] - off.droop_K_per_mV[k])
                        for k in off.droop_K_per_mV})


def run_one(cs, gf, prof, chip, salt, sq, told=None):
    c, corner = readings.read_circuit(cs, "asap7_ring", prof, chip, salt, sq)
    if told is not None:
        c = CaseSet({**c.a, "noise_K": told})
    r, _ = score(c, ["average", "field_model"], estimators={"field_model": FieldModel(gf=gf)})
    cmp_ = r["comparisons"]["field_model - average"]
    return {"corner": corner, "noise_K": float(c.noise_K), "n_boot": cmp_["top"]["rmse_K"]["n_boot"],
            "field_model": r["estimators"]["field_model"]["summary"], "average": r["estimators"]["average"]["summary"],
            "vs_average": cmp_}


def main(out, first, last):
    chips = list(range(int(first), int(last) + 1))
    os.makedirs(out, exist_ok=True)
    if any(os.path.exists(os.path.join(out, f)) for f in ("scores.json", "manifest.json", "result.json")):
        raise SystemExit(f"{out} already holds a run's output")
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
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F61", "inputs_sha256": hashes})
    sq, _, _, _ = g106.squeeze_mV(cs)
    tr = cs.idx("train")
    gf = GaussianField(energy=FieldModel().energy).fit(cs.T[tr].reshape(len(tr), -1))
    prof = {k: CircuitProfile.ring(json.load(open(os.path.join(ROOT, p))), "asap7") for k, p in DERIVES.items()}
    prof["control"] = amplified(prof["off"], prof["unmodelled"], C_CONTROL)
    res = {"case_set_sha256": cs.sha256(), "chips": chips, "salt": SALT, "c_control": C_CONTROL, "runs": {},
           "profiles": {k: {"error_K": v.error_K, "droop_K_per_mV": v.droop_K_per_mV} for k, v in prof.items()}}
    for chip in PARITY_CHIPS:
        res["runs"][f"parity_off/regulated/{chip}"] = run_one(cs, gf, prof["off"], chip, PARITY_SALT, None)
    for name, p in prof.items():                        # 'off' first: the others may be told its noise
        for supply, s in (("regulated", None), ("core_g97", sq)):
            for chip in chips:
                told = res["runs"][f"off/{supply}/{chip}"]["noise_K"] if name in TOLD_OFF else None
                res["runs"][f"{name}/{supply}/{chip}"] = run_one(cs, gf, p, chip, SALT, s, told)
            print(name, supply, "done", flush=True)
    now = inputs(cs)                       # scoring imports nothing new (checked), so the maps must be identical
    if now != hashes:
        raise SystemExit("code changed during the run; the scores are not recorded")
    manifest.write(os.path.join(out, "manifest.json"), {"gate": "F61", "inputs_sha256": now})
    manifest.write_json(res, os.path.join(out, "scores.json"))


if __name__ == "__main__":
    main(*sys.argv[1:4])
