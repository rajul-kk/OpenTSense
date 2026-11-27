"""G79 dry probe: a stable modal plant on the five warm inputs, fitted on train truth only. No solver is called.

Each input drives a bank of first-order modes, z[k+1] = a z[k] + (1 - a) u[k] with a = exp(-dt / tau), and a ridge
readout maps the stacked modes to the 16 sensor rises. The result is a Plant (A, B, C) for the floor's estimators.
Two pole sets are probed: the exploratory set from adequacy-v2.md and a set fixed by a rule from the train preamble.
"""

import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import floor
from opentsense.estimate.dynamic import Plant

READOUT_RIDGE = 1e-5
EXPLORATORY_POLES_S = (0.0005, 0.003, 0.012, 0.043)  # adequacy-v2.md section 2, chosen while looking at train fits
DECAY_SPACING_MS = 25
DECAY_ENDS_MS = (150, 175)  # last sample of each three-point preamble decay estimate
SHORT, LONG = 320, 384  # impulse lengths compared for the reconstructed gain, as in adequacy-v2.md


def mode_states(inputs, poles_s, dt):
    """(K, n_poles * m) states after each slot's update, from a zero state at handoff."""
    a = np.exp(-dt / np.asarray(poles_s))
    return np.hstack([lfilter([1 - ai], [1, -ai], inputs, axis=0) for ai in a]), a


def fit_plant(traces, poles_s, dt, ridge=READOUT_RIDGE):
    Z = np.vstack([mode_states(u, poles_s, dt)[0] for u, _ in traces])
    Y = np.vstack([y for _, y in traces])
    scale = np.linalg.norm(Z, axis=0)
    if not np.all(scale > 0):
        raise ValueError("a mode bank column is never excited on train")
    Zn = Z / scale
    readout = np.linalg.solve(Zn.T @ Zn + ridge * np.eye(Zn.shape[1]), Zn.T @ Y) / scale[:, None]
    m = traces[0][0].shape[1]
    a = np.exp(-dt / np.asarray(poles_s))
    diag = np.repeat(a, m)
    return Plant(A=np.diag(diag), B=np.vstack([(1 - ai) * np.eye(m) for ai in a]), C=readout.T)


def prediction_rmse(plant, traces):
    return float(floor.rms(np.concatenate([plant.simulate(u) - y for u, y in traces])))


def preamble_tau_s(raw, train, ambient_K, prefix, grid):
    """Dominant decay of the train preamble from three equally spaced slot-end rises per site."""
    step = round(DECAY_SPACING_MS / (1000 * grid.dt))
    taus = []
    for p in train:
        lagged = floor.slot_truth(raw[p] - ambient_K, grid)[: prefix * grid.m]
        for end_ms in DECAY_ENDS_MS:
            k3 = round(end_ms / (1000 * grid.dt))
            T1, T2, T3 = (lagged[k * grid.m - 1] for k in (k3 - 2 * step, k3 - step, k3))
            taus.append(-(step * grid.dt) / np.log((T3 - T2) / (T2 - T1)))
    taus = np.concatenate(taus)
    return float(np.median(taus)), [float(np.min(taus)), float(np.max(taus))]


def rule_poles(tau1, dt):
    """Declared rule: one slot, then the measured dominant mode and two quarter-steps below it."""
    return (dt, tau1 / 16, tau1 / 4, tau1)


def probe(prepared, poles_s, dt):
    train = prepared.training
    cal = {p: (prepared.coeffs[p], prepared.clean[p]) for p in prepared.cal}
    plant = fit_plant(list(train.values()), poles_s, dt)
    loo = {name: prediction_rmse(fit_plant([t for q, t in train.items() if q != name], poles_s, dt), [trace])
           for name, trace in train.items()}
    impulse = plant.markov(LONG)
    gain = floor.relative_gain_change(impulse[:SHORT].sum(axis=0), impulse.sum(axis=0))
    return {
        "poles_s": list(poles_s),
        "states": len(plant.A),
        "spectral_radius": float(np.max(np.abs(np.diag(plant.A)))),
        "train_rmse_K": prediction_rmse(plant, list(train.values())),
        "loo_rmse_K_by_program": loo,
        "cal_rmse_K_by_program": {p: prediction_rmse(plant, [t]) for p, t in cal.items()},
        "impulse_last_10_of_192_norm_fraction": float(np.linalg.norm(impulse[182:192]) / np.linalg.norm(impulse[:192])),
        f"reconstructed_gain_change_{SHORT}_to_{LONG}": gain,
        "loo_scope": "readout refit per omitted train program; poles, basis and warm reference held fixed",
    }


def main(truth_dir, out, preamble_ms):
    if out.exists():
        raise FileExistsError(out)
    plan, workloads, raw, ambient_K, pins = floor.load_truth(truth_dir, preamble_ms)
    prefix = round(preamble_ms / (1000 * floor.GRID.dt))
    prepared = floor.prepare(plan, workloads, raw, ambient_K, prefix)
    dt = floor.GRID.dt
    tau1, tau_range = preamble_tau_s(raw, prepared.train, ambient_K, prefix, floor.GRID)
    this = Path(__file__).resolve()
    pins.update({p: sha256(p.read_bytes()).hexdigest() for p in (this, Path(floor.__file__).resolve())})
    result = {
        "preamble_dominant_tau_s": {"median": tau1, "range": tau_range, "train_programs": prepared.train,
                                    "ends_ms": DECAY_ENDS_MS, "spacing_ms": DECAY_SPACING_MS},
        "exploratory": probe(prepared, EXPLORATORY_POLES_S, dt),
        "rule": probe(prepared, rule_poles(tau1, dt), dt),
        "limits": {"prediction_rmse_K": floor.SENSOR_STD_K, "tail_fraction": 0.10,
                   "gain_relative": floor.GAIN_REL_LIMIT},
        "scope": "Exploratory, train/cal truth only. The impulse tail and gain describe the fitted decay "
                 "and do not validate it; independent step evidence is required (adequacy-v2.md).",
        "inputs_sha256": {str(p): h for p, h in pins.items()},
        "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
        "complete": True,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: {m: v for m, v in result[k].items() if m != "loo_scope"}
                      for k in ("exploratory", "rule")} | {"tau1": tau1}, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("truth", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--preamble-ms", type=int, choices=(310,), default=310)
    args = parser.parse_args()
    main(args.truth, args.out, args.preamble_ms)
