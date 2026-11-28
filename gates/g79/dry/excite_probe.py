"""G79 option 2 probe: are the frozen plant's DC gains identifiable from the train inputs, and do random-dwell stimuli
fix it? No solver is called; everything runs on the pinned truth-v2 train traces and the pinned step-deck freeze.

1. Collinearity: variance inflation of each direction's slowest-mode regressor on the train inputs.
2. Stability: leave-one-train-program-out change of each direction's DC gain.
3. Planted recovery: simulate train outputs from a known plant (A: the frozen fit itself; B: the same with 20% of each
   direction's DC gain in an unmodelled 3*tau1 mode) plus G84's 0.1 K noise, refit the frozen four-mode bank on the real
   train inputs alone and with candidate stimulus units added, and report each direction's DC-gain relative error.
Candidate stimuli: per direction, levels {-a, 0, +a} held for random dwells, directions independent, every level change
checked so that no buried bin goes negative (the top die is fixed, as in the deck).
Output: dry/record/excite-probe-v3.json. Earlier records: v1 ran before the review fixes; in v2, levels of 0.75 |q| left
directions 2 and 4 at zero in some units, because the bin check blocked them.
"""

import argparse
import json
import os
import platform
import sys
from pathlib import Path

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import (
    deck,
    deck_score,
    deck_solve,
    direct_probe,
    floor,
    preamble_pilot,
)
from opentsense import manifest

FREEZE_V1 = deck_solve.cost.ROOT / "gates/g79/runs/step-deck-v1/freeze.json"
LEVEL_FRACTION = 0.5  # stimulus level per direction as a fraction of the deck's |q| (distinct from the deck's steps)
STIM_SLOTS = 1040  # post-handoff slots per stimulus unit (each unit also carries the 620-slot preamble)
DESIGNS = ((2, (160, 520)), (4, (160, 520)), (6, (160, 520)), (4, (40, 160)))  # (units, dwell range in slots)
DRAWS = 5
SLOW_SHARE = 0.2


def dc_gain(C, m):
    """(sensors, m) steady-state gain per input direction of a mode-bank readout (each mode has unit DC gain)."""
    return np.stack([C[:, j::m].sum(axis=1) for j in range(m)], axis=1)


def slow_vif(inputs, poles_s, dt):
    """Uncentred variance inflation (the readout has no intercept) of each direction's slowest-mode column regressed on
    all other unit-norm columns: 1 / residual sum of squares of that unit-norm column."""
    Z = np.vstack([direct_probe.mode_states(u, poles_s, dt)[0] for u in inputs])
    Zn = Z / np.linalg.norm(Z, axis=0)
    m = inputs[0].shape[1]
    out = []
    for j in range(m):
        col = (len(poles_s) - 1) * m + j
        others = np.delete(Zn, col, axis=1)
        beta, *_ = np.linalg.lstsq(others, Zn[:, col], rcond=None)
        resid = Zn[:, col] - others @ beta
        out.append(float(1 / max(resid @ resid, 1e-16)))
    return out


def dwell_stimulus(p_bot, d_bot, amp, n_slots, dwell, seed):
    """(n_slots, m) coefficient sequence; each direction re-draws its level at its own random dwell boundaries.
    A drawn level is kept only if every buried bin stays nonnegative given the other directions' current levels;
    otherwise the next shuffled level is tried, and the current level (feasible by induction) is the fallback."""
    rng = np.random.default_rng(seed)
    m = len(amp)
    u = np.zeros((n_slots, m))
    level = np.zeros(m)
    next_change = np.zeros(m, dtype=int)
    for k in range(n_slots):
        for j in range(m):
            if k == next_change[j]:
                for cand in rng.permutation((-1.0, 0.0, 1.0)) * amp[j]:
                    trial = level.copy()
                    trial[j] = cand
                    if np.all(p_bot + d_bot @ trial >= 0):
                        level = trial
                        break
                next_change[j] = k + int(rng.integers(dwell[0], dwell[1] + 1))
        u[k] = level
    return u


def planted_recovery(real_inputs, truth_plant, poles_s, dt, stimuli, draws, seed, noise_K):
    """Median over noise draws of each direction's DC-gain relative error of the refitted bank."""
    t_poles, t_C = truth_plant
    m = real_inputs[0].shape[1]
    g_true = dc_gain(t_C, m)
    errs = []
    for draw in range(draws):
        rng = np.random.default_rng(seed + draw)
        train = [(u, direct_probe.mode_states(u, t_poles, dt)[0] @ t_C.T
                  + rng.normal(scale=noise_K, size=(u.shape[0], t_C.shape[0]))) for u in (*real_inputs, *stimuli)]
        g = dc_gain(direct_probe.fit_plant(train, poles_s, dt).C, m)
        errs.append([np.linalg.norm(g[:, j] - g_true[:, j]) / np.linalg.norm(g_true[:, j]) for j in range(m)])
    return np.median(errs, axis=0).tolist()


def run():
    _, pins, stack, _, _, plan, workloads, raw = deck.load_train_from_truth_v2()
    dies = tuple(d.name for d in stack.dies)
    mean = preamble_pilot.train_mean(plan, workloads)
    p0 = np.concatenate([mean[d] for d in dies])
    p_train = np.vstack([np.column_stack([workloads[p][0][d] for d in dies]) for p in plan])
    n_bins = p_train.shape[1] // 2
    prior = floor.incremental_prior(p_train, p0, np.kron(np.eye(2), np.ones((1, n_bins))))
    if deck_solve.array_sha256(p0) != deck_solve.P0_SHA256 or deck_solve.array_sha256(prior.D) != deck_solve.D_SHA256:
        raise ValueError("P0 or D differs from the step-deck pins (D's bits depend on OPENBLAS_NUM_THREADS; "
                         "run with the freeze record's runtime.openblas_num_threads)")
    traces, _ = deck_score.train_traces(plan, workloads, raw, stack.ambient_K, p0, prior, prefix=deck.PREAMBLE_SLOTS)
    freeze_doc = json.loads(FREEZE_V1.read_text(encoding="utf-8"))
    poles = tuple(freeze_doc["poles_s"])
    dt = deck_score.GRID.dt
    progs = sorted(traces)
    real = [traces[p][0] for p in progs]
    m = real[0].shape[1]
    full = direct_probe.fit_plant([traces[p] for p in progs], poles, dt)
    if deck_solve.array_sha256(np.ascontiguousarray(full.C, dtype="<f8")) != freeze_doc["full_C_sha256"]:
        raise ValueError("refitted readout differs from the frozen plant")
    g = dc_gain(full.C, m)
    loo = []
    for p in progs:
        g_p = dc_gain(direct_probe.fit_plant([traces[q] for q in progs if q != p], poles, dt).C, m)
        loo.append([float(np.linalg.norm(g_p[:, j] - g[:, j]) / np.linalg.norm(g[:, j])) for j in range(m)])
    amp = LEVEL_FRACTION * np.abs(np.asarray(deck_solve.STEP_Q))
    p_bot, d_bot = p0[n_bins:], prior.D[n_bins:]
    tau1 = poles[-1]
    truths = {"A_exact": (poles, full.C),
              "B_slow_mode": ((*poles, 3 * tau1), np.hstack([(1 - SLOW_SHARE) * full.C, SLOW_SHARE * g]))}
    designs = [{"units": 0, "dwell_slots": None}] + [{"units": n, "dwell_slots": list(d)} for n, d in DESIGNS]
    rows = []
    for design in designs:
        stim = [dwell_stimulus(p_bot, d_bot, amp, STIM_SLOTS, design["dwell_slots"], 100 + i)
                for i in range(design["units"])]
        min_bin = min((float((p_bot + stim_u @ d_bot.T).min()) for stim_u in stim), default=None)
        stim_rms = np.sqrt(np.mean(np.vstack(stim) ** 2, axis=0)).tolist() if stim else None
        unit_rms = [np.sqrt(np.mean(s ** 2, axis=0)).tolist() for s in stim]
        unit_nonzero = [np.mean(s != 0, axis=0).tolist() for s in stim]
        row = {**design, "seeds": [100 + i for i in range(design["units"])],
               "stimulus_sha256": [deck_solve.array_sha256(np.ascontiguousarray(s, dtype="<f8")) for s in stim],
               "stimulus_rms_W": stim_rms, "unit_stimulus_rms_W": unit_rms, "unit_nonzero_share": unit_nonzero,
               "min_buried_bin_W": min_bin}
        for name, plant in truths.items():
            row[f"gain_rel_err_{name}"] = planted_recovery(real, plant, poles, dt, stim, DRAWS, 1000,
                                                           floor.SENSOR_STD_K)
        rows.append(row)
    pins.update({p: manifest.file_sha256(p) for p in (Path(__file__).resolve(), FREEZE_V1)})
    return {
        "poles_s": list(poles),
        "train_programs": progs,
        "train_input_rms_W": np.sqrt(np.mean(np.vstack(real) ** 2, axis=0)).tolist(),
        "dc_gain_norm_K_per_W": [float(np.linalg.norm(g[:, j])) for j in range(m)],
        "slow_mode_vif": slow_vif(real, poles, dt),
        "loo_max_gain_change": np.max(loo, axis=0).tolist(),
        "stimulus": {"levels": "per direction {-a, 0, +a}, a = LEVEL_FRACTION * |deck q|", "a_W": amp.tolist(),
                     "slots": STIM_SLOTS, "feasibility": "every buried bin >= 0 at every slot"},
        "noise_K": floor.SENSOR_STD_K, "noise_seeds": [1000 + d for d in range(DRAWS)], "slow_share": SLOW_SHARE,
        "gain_rel_err": "median over noise draws of ||G_fit[:, j] - G_true[:, j]|| / ||G_true[:, j]||; truth A is the "
                        "v1 frozen readout; stimulus_rms_W pools all units of a design",
        "designs": rows,
        "inputs_sha256": {Path(p).resolve().relative_to(deck_solve.cost.ROOT).as_posix(): h for p, h in pins.items()},
        "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                    "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS")},
    }


def main(out):
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"{out} exists; records are never rewritten")
    doc = run()
    out.write_bytes((json.dumps(doc, indent=1, allow_nan=False) + "\n").encode("utf-8"))
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, nargs="?", default=Path(__file__).resolve().parent / "record/excite-probe-v3.json")
    main(parser.parse_args().out)
