"""G79 dry noise floor from completed 3D-ICE site traces. No solver is called.

Identify a causal finite impulse response on train runs, then realise candidate
orders with ERA. Tune on calibration programs with leave-one-program-out
selection for the reported floor. The three separate aggregates describe noise
repeatability, variation between programs and the provisional decision rule.
"""

import argparse
import json
import os
import platform
import sys
from dataclasses import dataclass, replace
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy import __version__ as scipy_version

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import cost, truth
from opentsense import manifest
from opentsense.estimate.dynamic import (
    KalmanEstimator,
    Plant,
    PowerPrior,
    QuasiStaticEstimator,
    era,
)
from opentsense.estimate.trace import (
    SlotGrid,
    rail_observation,
    sample_temperature,
    sensor_lag,
)

GRID = truth.GRID
SENSOR_TAU_S = 1e-3
SENSOR_STD_K = 0.1  # G84's registered starting noise, gates/g84/registration.md.
RANK = 6  # Fixed for the dry probe. Mean and both die-total directions are retained.
HORIZON = 192  # 96 ms FIR from ambient; report the fitted tail and validation prediction errors.
RIDGE = 1e-4
ORDERS = (2, 4, 6, 8, 12, 16)
TAUS_S = (0.002, 0.01, 0.04)
QS_SIGMA_K = (0.1, 0.3, 1.0, 3.0)
TUNE_SEEDS = (51, 52, 53)
FLOOR_SEEDS = tuple(range(61, 71))
BAR_PCT = 10.0
WARM_ORDERS = (1, *ORDERS, 20, 24, 32)
WARM_TAUS_S = (0.0005, 0.001, *TAUS_S, 0.08, 0.16)
WARM_QS_SIGMA_K = (0.05, *QS_SIGMA_K, 6.0, 10.0)
LONG_HORIZON = 2 * HORIZON
GAIN_REL_LIMIT = 0.10


def load_truth(out, preamble_ms=0):
    """Check the independent input plan, record end marker and every site file before scoring."""
    pilot, pins, stack, sites, bins, plan, workloads = truth.load_batch()
    record_path = out / "record.json"
    data = record_path.read_bytes()
    record = json.loads(data)
    key, units = record["key"], record["units"]
    dies = tuple(d.name for d in stack.dies)
    pins.update(truth.code_pins(pilot))
    prefix, mean = truth.warm_start(plan, workloads, pins, preamble_ms)
    expected = truth.batch_key(pilot, pins, stack, sites, bins, plan, prefix, mean, data)
    if (record["complete"] is not True or set(units) != set(plan)
            or key != {**expected, "runtime": key.get("runtime")} or not key.get("runtime")
            or dies != ("top", "bot")):
        raise ValueError("incomplete truth or different input plan, solver, stack, sites or time grid")
    raw = {p: truth.read_unit(out, p, plan[p], units[p], sites, dies, prefix) for p in plan}
    pins[record_path] = sha256(data).hexdigest()
    pins.update({out / unit["site_file"]: unit["site_sha256"] for unit in units.values()})
    truth.check_inputs(pins)
    return plan, workloads, raw, stack.ambient_K, pins


def slot_truth(raw_rise, grid=GRID):
    """Apply the same right-end hold and zero sensor start to any raw operator or solver truth."""
    return sensor_lag(raw_rise, grid, SENSOR_TAU_S, initial_rise=0)


def workload_signal(raw_rise, slots, prefix, grid=GRID):
    """Carry the sensor through the prefix, then return its handoff and workload rows."""
    if len(raw_rise) != (slots + prefix) * grid.m:
        raise ValueError("truth rows differ from the preamble and workload plan")
    lagged = slot_truth(raw_rise, grid)
    cut = prefix * grid.m
    handoff = lagged[cut - 1] if cut else np.zeros(lagged.shape[1])
    return handoff, lagged[cut:]


def incremental_prior(power, power_ref, rail_rows):
    """Retain the buried rail and four train PCs. The top bins are fixed in power_ref."""
    i = power.shape[1] // 2
    delta = power - power_ref
    if not np.allclose(delta[:, :i], 0, rtol=0, atol=1e-12):
        raise ValueError("incremental plant requires a fixed top load")
    rank = RANK - 1
    bot = PowerPrior.fit(delta[:, i:], rank, GRID.dt, WARM_TAUS_S[0], keep=rail_rows[1:2, i:])
    if np.linalg.matrix_rank(bot.coefficients(delta[:, i:])) != rank:
        raise ValueError("train power does not excite all five warm input directions")
    return replace(bot, D=np.pad(bot.D, ((i, 0), (0, 0))))


def identify(train, horizon=HORIZON, ridge=RIDGE):
    """Fit h[j] for y[k] = sum(h[j] @ c[k-j]). Reset the prehistory to zero for every train program."""
    regressors, readings = [], []
    for inputs, obs in train:
        if len(inputs) != len(obs):
            raise ValueError("input and output slot counts differ in identification")
        u = np.pad(inputs, ((horizon - 1, 0), (0, 0)))
        # sliding_window_view puts the lag axis last. Make lag 0 the completed input of this slot.
        lagged = np.lib.stride_tricks.sliding_window_view(u, horizon, axis=0).transpose(0, 2, 1)[:, ::-1]
        regressors.append(lagged.reshape(len(inputs), -1))
        readings.append(obs)
    X, Y = np.concatenate(regressors), np.concatenate(readings)
    n_inputs = train[0][0].shape[1]
    if len(X) < X.shape[1]:
        raise ValueError("too few train rows for the requested FIR horizon")
    scale = np.linalg.norm(X, axis=0)
    if not np.all(np.isfinite(scale) & (scale > 0)):
        raise ValueError("FIR train inputs have a missing excitation direction")
    X /= scale
    U, singular, Vt = np.linalg.svd(X, full_matrices=False)
    rank = int(np.count_nonzero(singular > 1e-10 * singular[0]))
    if rank != X.shape[1]:
        raise ValueError(f"FIR train excitation rank {rank} of {X.shape[1]}")
    beta = Vt.T @ ((singular / (singular**2 + ridge))[:, None] * (U.T @ Y))
    h = (beta / scale[:, None]).reshape(horizon, n_inputs, Y.shape[1]).transpose(0, 2, 1)
    return h, {"train_rows": len(X), "lagged_input_columns": X.shape[1], "excitation_rank": rank,
               "excitation_condition": float(singular[0] / singular[-1]),
               "train_fir_RMSE_K": float(rms(Y - X @ beta)),
               "fir_last_up_to_10_slots_norm_fraction": float(np.linalg.norm(h[-10:]) / np.linalg.norm(h))
               if np.any(h) else 0.0}


def rms(delta):
    return np.sqrt(np.mean(np.square(delta)))


def analytic_check():
    """Check train-trace ERA against a known two-node thermal model and its row-end sensor state."""
    decay = np.exp(-GRID.step / SENSOR_TAU_S)
    A = np.diag([0.72, 0.83])
    B = np.array([[0.2, 0.02], [0.01, 0.13]])
    eye = np.eye(2)
    thermal = Plant(A, B, eye)
    # Build the exact discrete sensor state for the right-end hold, then lift to slot ends.
    refined_A = np.block([[A, np.zeros_like(A)], [(1 - decay) * A, decay * eye]])
    refined_B = np.vstack([B, (1 - decay) * B])
    exact = Plant(np.linalg.matrix_power(refined_A, GRID.m),
                  sum(np.linalg.matrix_power(refined_A, i) @ refined_B for i in range(GRID.m)),
                  np.column_stack([np.zeros_like(A), eye]))

    def samples(power):
        raw = thermal.simulate(power.repeat(GRID.m, axis=0))
        return sample_temperature(slot_truth(raw), GRID, len(power), 0, None)

    rng = np.random.default_rng(179)
    train = [rng.uniform(0, 2, size=(320, 2)) for _ in range(2)]
    h, _ = identify([(p, samples(p)) for p in train], horizon=64, ridge=0)
    fitted = era(h, order=4, rows=12)
    probe = np.zeros((90, 2))
    probe[3:10, 0] = 1
    probe[8:24, 1] = 2
    known = exact.simulate(probe)
    alignment = float(np.max(np.abs(known - samples(probe))))
    prediction = float(np.max(np.abs(known - fitted.simulate(probe))))
    gain = float(np.max(np.abs(exact.steady_gain() - fitted.steady_gain())))
    if alignment > 1e-12 or max(prediction, gain) > 1e-9:
        raise ValueError("analytic check failed the row-end hold or recovered plant")
    return {"row_end_max_abs_K": alignment, "prediction_max_abs_K": prediction, "steady_gain_max_abs_K_per_W": gain}

def score_rows(n_slots):
    rows = GRID.sample_times(n_slots) > cost.EARLY_S
    if not rows.any():
        raise ValueError("no observations strictly after 5 ms")
    return rows


def observations(signal, totals, stated, program, seed, noisy=True, grid=GRID, rail_ref=0):
    # Independent per-program channels. Stable program identity keeps existing draws when units are added.
    tag = int.from_bytes(sha256(program.encode("ascii")).digest()[:8], "little")
    temp, rail = np.random.SeedSequence([seed, tag]).spawn(2)
    temp_rng, rail_rng = np.random.default_rng(temp), np.random.default_rng(rail)
    sigma = SENSOR_STD_K if noisy else 0
    Y = sample_temperature(signal, grid, len(totals), sigma, temp_rng)
    rails, errors = rail_observation(totals, stated, rail_rng)
    return Y, rails - rail_ref, errors


def arm_rmse(estimator, observed, power, buried, power_ref=0):
    guess = estimator.prior.powers(estimator.run(*observed)) + power_ref
    if guess.shape != power.shape or not np.isfinite(guess).all():
        raise ValueError("arm did not produce one finite estimate per bin and slot")
    return float(rms((guess - power)[score_rows(len(power)), buried]))


def pair(bench, kalman):
    if not (isfinite(bench) and bench >= 0 and isfinite(kalman) and kalman >= 0):
        raise ValueError("invalid paired RMSE")
    return {"quasi_static_RMSE_W_per_bin": bench, "kalman_RMSE_W_per_bin": kalman,
            "reduction_W_per_bin": bench - kalman,
            "reduction_pct": 100 * (1 - kalman / bench) if bench > 0 else None}


def paired_scores(baseline, kalman, observed, power, buried, power_ref=0):
    """Use exactly the same readings, rail, fixed rail std, power bins and mask for both arms."""
    return pair(arm_rmse(baseline, observed, power, buried, power_ref),
                arm_rmse(kalman, observed, power, buried, power_ref))


def reaches_bar(percent):
    # Permit roundoff at the inclusive boundary (e.g. 100 * (1 - 0.9)).
    return percent >= BAR_PCT - 1e-12


def summarize(pairs):
    """Mean repeats within each program, then weight programs equally. Bootstrap program means only."""
    percent = [[row["reduction_pct"] for row in rows] for rows in pairs.values()]
    if any(p is None for rows in percent for p in rows):
        raise ValueError("percentage is undefined for a zero quasi-static RMSE")
    x = np.array(percent)
    means = x.mean(axis=1)
    watts = np.array([[r["reduction_W_per_bin"] for r in rows] for rows in pairs.values()]).mean(axis=1)
    pick = np.random.default_rng(79).integers(len(means), size=(10000, len(means)))
    lower = float(np.quantile(means[pick].mean(axis=1), 0.05))
    point = float(means.mean())
    repeats = x.mean(axis=0)
    noise_sd = float(repeats.std(ddof=1))
    return {"programs": len(means), "noise_repeats": x.shape[1], "mean_reduction_pct": point,
            "lower_95_pct_program_bootstrap": lower, "bound_scale": "relative (per-pair percent, program means)",
            "between_program_sd_pct": float(means.std(ddof=1)),
            "paired_sweep_sd_pct": noise_sd, "three_times_paired_sweep_sd_pct": 3 * noise_sd,
            "paired_sweep_sd_scope": "noise only, for these programs and fixed fold recipes; excludes solver "
                                     "step and recipe selection",
            "paired_sweep_range_pct": [float(repeats.min()), float(repeats.max())],
            "mean_reduction_W_per_bin": float(watts.mean()),
            "lower_95_W_per_bin_program_bootstrap": float(np.quantile(watts[pick].mean(axis=1), 0.05)),
            "program_means_pct": dict(zip(pairs, means.tolist(), strict=True)),
            "within_program_sd_pct": dict(zip(pairs, x.std(axis=1, ddof=1).tolist(), strict=True)),
            "mean_reaches_10pct": reaches_bar(point),
            "clears_dry_10pct_rule": reaches_bar(point) and lower > 0}


def load_step_truth(pins):
    """GF-2: the cost probe's depthconv site traces at both steps, authenticated by its pinned record."""
    pilot = json.loads(truth.read_pinned(truth.PILOT, truth.PILOT_SHA))
    folder = cost.ROOT / "gates/g79/runs/cost-v1"
    out = {"program": pilot["program"], "truth": {}}
    for stage in pilot["stages"]:
        path = folder / stage["site_file"]
        pins[path] = stage["site_sha256"]
        with np.load(path, allow_pickle=False) as data:
            grid = SlotGrid(cost.SLOT_S, stage["step_s"])
            temps = data["temperature_K"]
            if temps.shape[0] != pilot["slots"] * grid.m:
                raise ValueError(f"{path}: rows differ from the cost probe plan")
            out["truth"][f"{stage['step_s'] * 1e3:g}ms"] = (temps, grid)
    return out


def adequacy_checks(train, h, fir, plants, selected, grids, *, long_horizon=LONG_HORIZON):
    """L87 on the training traces and the all-cal/fold recipes, ahead of paired scoring."""
    orders = sorted({c["order"] for c in selected.values()})

    def realise(markov, order):
        return era(markov, order=order, rows=min(16, len(markov) - 2))

    def prediction(plant, traces):
        return float(rms(np.concatenate([plant.simulate(u) - y for u, y in traces])))

    def refit(traces, horizon):
        try:
            return identify(tuple(traces), horizon=horizon)[0], None
        except ValueError as exc:
            return None, str(exc)

    train_era = {o: prediction(plants[o], train.values()) for o in orders}
    loo, errors = {o: {} for o in orders}, {}
    for name, trace in train.items():
        markov, error = refit((t for p, t in train.items() if p != name), len(h))
        if error:
            errors[name] = error
            continue
        for order in orders:
            try:
                loo[order][name] = prediction(realise(markov, order), [trace])
            except (ValueError, np.linalg.LinAlgError) as exc:
                errors[f"{name}/order{order}"] = str(exc)

    long_h, long_error = refit(train.values(), long_horizon)
    fir_gain_delta = None
    gain = {}
    if long_h is not None:
        base_gain = h.sum(axis=0)
        fir_gain_delta = relative_gain_change(base_gain, long_h.sum(axis=0))
        for order in orders:
            try:
                gain[order] = relative_gain_change(plants[order].steady_gain(), realise(long_h, order).steady_gain())
            except (ValueError, np.linalg.LinAlgError) as exc:
                errors[f"long/order{order}"] = str(exc)
    edge = {name: [k for k, values in grids.items() if config[k] in (values[0], values[-1])]
            for name, config in selected.items()}
    tail = fir["fir_last_up_to_10_slots_norm_fraction"]
    checks = {
        "fir_tail": len(h) > 10 and tail < 0.10,
        "fir_train_rmse": fir["train_fir_RMSE_K"] <= SENSOR_STD_K,
        "era_train_rmse": all(v <= SENSOR_STD_K for v in train_era.values()),
        "leave_one_train_program_out": all(set(values) == set(train)
                                           and all(v <= SENSOR_STD_K for v in values.values())
                                           for values in loo.values()),
        "longer_horizon_gain": long_horizon > len(h) and fir_gain_delta is not None
        and fir_gain_delta <= GAIN_REL_LIMIT and set(gain) == set(orders)
        and all(v is not None and v <= GAIN_REL_LIMIT for v in gain.values()),
        "settings_interior": not any(edge.values()),
    }
    # The refits hold the train-defined operating point and common power basis fixed.
    return {"pass": all(checks.values()), "checks": checks, "fir_tail_fraction": tail, "fir_horizon_slots": len(h),
            "fir_train_rmse_K": fir["train_fir_RMSE_K"], "era_train_rmse_K_by_order": train_era,
            "loo_era_rmse_K_by_order_program": loo, "refit_errors": errors,
            "longer_horizon_slots": long_horizon, "longer_fit_error": long_error,
            "relative_fir_gain_change": fir_gain_delta, "relative_era_gain_change_by_order": gain,
            "gain_relative_limit": GAIN_REL_LIMIT, "prediction_rmse_limit_K": SENSOR_STD_K, "grid_edges": edge,
            "loo_scope": "refit FIR and ERA; common warm reference, basis and selected orders fixed"}


def relative_gain_change(short, long):
    norm = np.linalg.norm(short)
    delta = np.linalg.norm(short - long)
    if not np.isfinite(norm) or not np.isfinite(delta):
        return None
    if norm == 0:
        return 0.0 if delta == 0 else None
    return float(delta / norm)


@dataclass(frozen=True)
class Prepared:
    """Train/cal split, power coefficients and lagged sensor truth shared by the floor and its probes."""
    train: list
    cal: list
    power: dict
    buried: slice
    rail_rows: np.ndarray
    power_ref: object
    rail_ref: object
    stated: np.ndarray
    prior: PowerPrior
    coeffs: dict
    split_signal: dict
    sensor_ref: object
    signals: dict
    clean: dict
    projection: dict
    training: dict


def prepare(plan, workloads, raw, ambient_K, prefix=0):
    splits = {p: u["split"] for p, u in plan.items()}
    train = [p for p in splits if splits[p] == "train"]
    cal = [p for p in splits if splits[p] == "cal"]
    if len(train) < 1 or len(cal) < 2 or set(splits.values()) != {"train", "cal"}:
        raise ValueError("need train traces and at least two disjoint calibration programs")
    power = {p: np.column_stack([workloads[p][0][d] for d in ("top", "bot")]) for p in plan}
    n_bins = power[train[0]].shape[1] // 2
    buried = slice(n_bins, None)
    rail_rows = np.kron(np.eye(2), np.ones((1, n_bins)))
    P = np.vstack([power[p] for p in train])
    reference = truth.train_mean(plan, workloads) if prefix else None
    power_ref = np.concatenate([reference[d] for d in ("top", "bot")]) if prefix else 0
    if prefix and any(not np.allclose(p[:, :n_bins], power_ref[:n_bins], rtol=0, atol=1e-12) for p in power.values()):
        raise ValueError("warm workload requires the declared fixed top load on all programs")
    rail_ref = power_ref @ rail_rows.T if prefix else 0
    stated = 0.02 * (rail_ref if prefix else (P @ rail_rows.T).mean(axis=0))
    prior = (incremental_prior(P, power_ref, rail_rows) if prefix
             else PowerPrior.fit(P, RANK, GRID.dt, TAUS_S[0], keep=rail_rows))
    coeffs = {p: prior.coefficients(power[p] - power_ref) for p in plan}
    split_signal = {p: workload_signal(raw[p] - ambient_K, plan[p]["slots"], prefix) for p in plan}
    sensor_ref = np.mean([split_signal[p][0] for p in train], axis=0) if prefix else 0
    signals = {p: rows - sensor_ref for p, (_, rows) in split_signal.items()}
    clean = {p: sample_temperature(signals[p], GRID, plan[p]["slots"], 0, None) for p in plan}
    projection = {p: float(rms((prior.powers(coeffs[p]) + power_ref - power[p])
                              [score_rows(len(power[p])), buried])) for p in plan}
    training = {p: (coeffs[p], clean[p]) for p in train}
    return Prepared(train, cal, power, buried, rail_rows, power_ref, rail_ref, stated, prior, coeffs, split_signal,
                    sensor_ref, signals, clean, projection, training)


def run(plan, workloads, raw, ambient_K, step_raw=None, *, prefix=0):
    if prefix and step_raw is not None:
        raise ValueError("warm step sensitivity requires a separately matched warm cost record")
    d = prepare(plan, workloads, raw, ambient_K, prefix)
    train, cal, power, buried, rail_rows = d.train, d.cal, d.power, d.buried, d.rail_rows
    power_ref, rail_ref, stated, prior, coeffs = d.power_ref, d.rail_ref, d.stated, d.prior, d.coeffs
    split_signal, sensor_ref, signals, clean = d.split_signal, d.sensor_ref, d.signals, d.clean
    projection, training = d.projection, d.training
    orders = WARM_ORDERS if prefix else ORDERS
    taus = WARM_TAUS_S if prefix else TAUS_S
    sigmas = WARM_QS_SIGMA_K if prefix else QS_SIGMA_K
    h, fit = identify(tuple(training.values()))
    plants, predictions, rejected = {}, {}, {}
    for order in orders:
        try:
            plant = era(h, order=order, rows=16)
        except ValueError as exc:
            rejected[order] = str(exc)
            continue
        plants[order] = plant
        predictions[order] = {
            "spectral_radius": float(np.max(np.abs(np.linalg.eigvals(plant.A)))),
            "prediction_RMSE_K": {p: float(rms((plant.simulate(coeffs[p]) - clean[p])[score_rows(len(power[p]))]))
                                  for p in plan},
            "dc_gain_K_per_W_coeff": plant.steady_gain().tolist(),
        }
    if not plants:
        raise ValueError(f"no stable train ERA candidate: {rejected}")

    tune_obs = {p: [observations(signals[p], workloads[p][1], stated, p, seed, rail_ref=rail_ref)
                    for seed in TUNE_SEEDS] for p in cal}
    tuning = {}
    for order, plant in plants.items():
        filters = {
            "kalman": [KalmanEstimator(plant, replace(prior, phi=float(np.exp(-GRID.dt / tau))),
                                        SENSOR_STD_K, rail_rows) for tau in taus],
            "quasi_static": [QuasiStaticEstimator(plant, prior, sigma, rail_rows) for sigma in sigmas],
        }
        tuning[order] = {arm: {p: [float(np.mean([arm_rmse(est, obs, power[p], buried, power_ref)
                                                  for obs in tune_obs[p]]))
                                   for est in estimators] for p in cal} for arm, estimators in filters.items()}

    def select(programs):
        order = min(plants, key=lambda o: np.mean([predictions[o]["prediction_RMSE_K"][p] for p in programs]))
        tune = tuning[order]
        i = int(np.argmin(np.mean([tune["kalman"][p] for p in programs], axis=0)))
        j = int(np.argmin(np.mean([tune["quasi_static"][p] for p in programs], axis=0)))
        return {"order": order, "kalman_tau_s": taus[i], "quasi_static_effective_sigma_K": sigmas[j]}

    folds = {}
    for p in cal:
        others = [q for q in cal if q != p]
        folds[p] = {"tune_programs": others, **select(others)}
    recipe = select(cal)
    adequacy = None
    if prefix:
        grids = {"order": orders, "kalman_tau_s": taus, "quasi_static_effective_sigma_K": sigmas}
        adequacy = adequacy_checks(training, h, fit, plants, {**folds, "all_cal": recipe}, grids)
    pairs, degraded, perturbed, step_check = {}, {}, {}, None
    for p, config in folds.items():
        plant = plants[config["order"]]
        phi = float(np.exp(-GRID.dt / config["kalman_tau_s"]))
        kal = KalmanEstimator(plant, replace(prior, phi=phi), SENSOR_STD_K, rail_rows)
        qs = QuasiStaticEstimator(plant, prior, config["quasi_static_effective_sigma_K"], rail_rows)
        # Predeclared near-miss controls (L76): the same Kalman with tau halved and doubled, same order and baseline.
        near = {f"tau_x{k}": KalmanEstimator(plant, replace(prior, phi=float(np.exp(
                    -GRID.dt / (k * config["kalman_tau_s"])))), SENSOR_STD_K, rail_rows) for k in (0.5, 2)}
        pairs[p], degraded[p] = [], []
        for name in near:
            perturbed.setdefault(name, {})[p] = []
        for seed in FLOOR_SEEDS:
            obs = observations(signals[p], workloads[p][1], stated, p, seed, rail_ref=rail_ref)
            comparison = paired_scores(qs, kal, obs, power[p], buried, power_ref)
            pairs[p].append({"seed": seed, **comparison})
            # Deliberate zero-buried ablation, scored against the same target and mask (gross wiring check).
            zero = float(rms(power[p][score_rows(len(power[p])), buried]))
            degraded[p].append(pair(comparison["quasi_static_RMSE_W_per_bin"], zero))
            for name, est in near.items():
                perturbed[name][p].append(pair(comparison["quasi_static_RMSE_W_per_bin"],
                                               arm_rmse(est, obs, power[p], buried, power_ref)))
        if step_raw is not None and p == step_raw["program"]:
            step = {}
            for label, (raw_rise, grid) in step_raw["truth"].items():
                sig = slot_truth(raw_rise - ambient_K, grid)
                rows = [paired_scores(qs, kal, observations(sig, workloads[p][1], stated, p, seed, grid=grid), power[p], buried)
                        for seed in FLOOR_SEEDS]
                step[label] = float(np.mean([r["reduction_pct"] for r in rows]))
            step_check = {"program": p, "mean_reduction_pct_by_truth_step": step,
                          "movement_pct_points": abs(step["0.125ms"] - step["0.0625ms"]),
                          "note": "same fold fit, seeds and slot mask; each truth lagged on its own row grid"}

    summary, control = summarize(pairs), summarize(degraded)
    near_miss = {name: summarize(rows) for name, rows in perturbed.items()}
    # Swapped arms fail whenever the real comparison passes, so they are reported but establish nothing for L76.
    reverse = {p: [pair(r["kalman_RMSE_W_per_bin"], r["quasi_static_RMSE_W_per_bin"]) for r in rows]
               for p, rows in pairs.items()}
    swapped = summarize(reverse)
    result = {"fit": {**fit, "train_programs": train, "fir_horizon_slots": HORIZON, "fir_ridge": RIDGE,
                    "basis_rank": len(prior.mu), "basis_projection_RMSE_W_per_buried_bin": projection,
                    "era_candidates": predictions, "rejected_era_candidates": rejected},
            "settings": {"temperature_noise_K": SENSOR_STD_K, "sensor_tau_s": SENSOR_TAU_S,
                         "sensor_hold": "hold row-end rise over its row, zero initial sensor rise",
                         "stated_rail_std_W": stated.tolist(), "tune_seeds": TUNE_SEEDS, "floor_seeds": FLOOR_SEEDS,
                         "kalman_tau_grid_s": taus, "quasi_static_effective_sigma_grid_K": sigmas,
                         "score_slot_end_strictly_after_s": cost.EARLY_S, "bar_pct": BAR_PCT,
                         "reduction_pct": "100 * (quasi_static_RMSE - kalman_RMSE) / quasi_static_RMSE per pair",
                         "group_bootstrap_draws": 10000, "group_bootstrap_seed": 79},
            "held_out_from_tuning": folds, "tuning_RMSE_W_per_bin": tuning,
            "recipe_selected_on_all_cal": recipe,
            "scored_slots_by_program": {p: int(score_rows(len(power[p])).sum()) for p in cal},
            "pairs_by_program": pairs, "noise_floor": summary,
            "L76": {"near_miss_kalman": near_miss, "zero_buried_wiring_check": control, "swapped_arms": swapped,
                    "near_miss_fails_mean": {k: not v["mean_reaches_10pct"] for k, v in near_miss.items()},
                    "near_miss_fails_rule": {k: not v["clears_dry_10pct_rule"] for k, v in near_miss.items()},
                    "status": "open until a predeclared near-miss control fails; never shop for one"},
            "step_sensitivity": step_check,
            "scope": "Exploratory calibration floor. Program bootstrap has only four groups and keeps "
                     "each program's selected fold recipe fixed. The FIR is identified from noise-free, "
                     "lagged train truth with known train power coefficients; the two arms use the plant "
                     "differently (Kalman reads A, B, C; quasi-static uses its steady gain). The separate "
                     "matched PACT control is pending."}


    if prefix:
        result["adequacy"] = adequacy
        result["comparison_interpretable"] = adequacy["pass"]
        if not adequacy["pass"]:
            result["scope"] += " The comparison is not interpretable because the plant adequacy checks failed."
        result["settings"].update(preamble_slots=prefix, preamble_rows=prefix * GRID.m, order_grid=orders,
                                  power_reference_W_per_bin=power_ref.tolist(),
                                  rail_reference_W=rail_ref.tolist(), sensor_reference_rise_K=sensor_ref.tolist(),
                                  handoff_sensor_max_deviation_K_by_program={
                                      p: float(np.max(np.abs(start - sensor_ref))) for p, (start, _) in split_signal.items()
                                  },
                                  sensor_hold="right-end row hold, carry sensor state from the warm preamble")
        result["step_sensitivity"] = {"available": False, "reason": "no matched warm 0.0625 ms truth",
                                      "preamble_slots": prefix}
    return result


def main(in_dir, out, preamble_ms=0):
    if out.exists():
        raise FileExistsError(out)
    plan, workloads, raw, ambient_K, pins = load_truth(in_dir, preamble_ms)
    this = Path(__file__).resolve()
    dynamic = cost.ROOT / "opentsense/estimate/dynamic.py"
    pins.update({p: manifest.file_sha256(p) for p in (this, dynamic)})
    control = analytic_check()
    prefix = round(preamble_ms / (1000 * GRID.dt))
    result = run(plan, workloads, raw, ambient_K, None if prefix else load_step_truth(pins), prefix=prefix)
    result["analytic_control"] = control
    truth.check_inputs(pins)
    result["inputs_sha256"] = {str(p): h for p, h in pins.items()}
    result["runtime"] = {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy_version,
                         "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS")}
    result["complete"] = True
    out.parent.mkdir(parents=True, exist_ok=True)
    # Publish the complete JSON in one operation without replacing an existing attempt.
    with TemporaryDirectory(prefix=".floor-", dir=out.parent) as scratch:
        staged = Path(scratch) / out.name
        staged.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.link(staged, out)
    print(json.dumps({"noise_floor": result["noise_floor"], "L76": result["L76"]["near_miss_fails_rule"],
                      "adequacy_pass": result.get("adequacy", {}).get("pass")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("truth", type=Path, help="completed truth directory")
    parser.add_argument("out", type=Path, help="new floor result JSON")
    parser.add_argument("--preamble-ms", type=int, choices=(0, 310), default=0)
    args = parser.parse_args()
    main(args.truth, args.out, args.preamble_ms)
