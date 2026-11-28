"""G79 step deck scoring: train-only plant freeze, the absolute reference check, and the L87 deck checks.

Design: dry/step-deck.md. Every function takes its inputs as arguments; the stage wiring reads the pinned files.
Directions are the deck's zero-based input coefficients; a pilot scores only the directions it has (ref and d4).
"""

import numpy as np

from gates.g79.dry import direct_probe, floor
from opentsense.estimate.dynamic import markov_from_steps
from opentsense.estimate.trace import sample_temperature

GRID = floor.GRID
PREAMBLE_SLOTS = 620
STEP_SLOTS = 520
WINDOW = 52  # final 10% of the hold
POST_5MS = 10  # slots strictly after 5 ms
TAIL_HORIZONS = (192, 256)
SYS_CONVERGENCE = ((256, 512),)
MODEL_CONVERGENCE = ((256, 512), (192, 384))
AGREEMENT_HORIZONS = (256, 512)
LIMIT_REL = 0.10
LIMIT_K = floor.SENSOR_STD_K
TAIL_LAGS = 10
ABSOLUTE_LIMIT_K = 0.05
SIGNAL_MIN_K = 0.1


def train_traces(plan, workloads, raw, ambient_K, power_ref, prior, prefix=PREAMBLE_SLOTS):
    """(u, y) per train program, as floor.prepare builds them, from train units only."""
    train = [p for p, unit in plan.items() if unit["split"] == "train"]
    if not train or any(plan[p]["split"] != "train" for p in raw):
        raise ValueError("train_traces takes train units only")
    split = {p: floor.workload_signal(raw[p] - ambient_K, plan[p]["slots"], prefix) for p in train}
    sensor_ref = np.mean([split[p][0] for p in train], axis=0)
    traces = {}
    for p in train:
        power = np.column_stack([workloads[p][0][d] for d in ("top", "bot")])
        y = sample_temperature(split[p][1] - sensor_ref, GRID, plan[p]["slots"], 0, None)
        traces[p] = (prior.coefficients(power - power_ref), y)
    return traces, sensor_ref


def freeze_plants(traces, raw, ambient_K, prefix=PREAMBLE_SLOTS, *, extra_readout_traces=None):
    """Full four-mode plant at the recorded rule poles, and the control without tau1."""
    train = sorted(traces)
    tau1, tau_range = direct_probe.preamble_tau_s(raw, train, ambient_K, prefix, GRID)
    poles = direct_probe.rule_poles(tau1, GRID.dt)
    fit_traces = [traces[p] for p in train]
    if extra_readout_traces is not None:
        fit_traces.extend(extra_readout_traces)
    full = direct_probe.fit_plant(fit_traces, poles, GRID.dt)
    reduced = direct_probe.fit_plant(fit_traces, poles[:3], GRID.dt)
    return {"tau1_s": tau1, "tau1_range_s": tau_range, "poles_s": list(poles), "full": full, "reduced": reduced}


def step_rows(k):
    """Zero-based solver row of post-handoff slot k (first sample 0.5 ms after handoff)."""
    return (PREAMBLE_SLOTS + np.asarray(k) + 1) * GRID.m - 1


def response(unit_raw, ref_raw, ambient_K):
    """R (STEP_SLOTS, sites): lagged step unit minus lagged reference at post-handoff slot ends, in K.
    Refuses a unit whose raw preamble differs from the reference's (they share load and initial state)."""
    n_rows = (PREAMBLE_SLOTS + STEP_SLOTS) * GRID.m
    cut = PREAMBLE_SLOTS * GRID.m
    for a in (unit_raw, ref_raw):
        if a.shape[0] != n_rows or a.ndim != 2 or not np.isfinite(a).all():
            raise ValueError(f"unit rows {a.shape} differ from the planned {n_rows} or are not finite")
    if unit_raw.shape != ref_raw.shape or not np.array_equal(unit_raw[:cut], ref_raw[:cut]):
        raise ValueError("raw preamble rows differ from the reference")
    rows = step_rows(np.arange(STEP_SLOTS))
    return floor.slot_truth(unit_raw - ambient_K)[rows] - floor.slot_truth(ref_raw - ambient_K)[rows]


def absolute_check(ref_raw, steady_K, handoff_K):
    """Reference baseline in absolute K against the pinned warm steady record (strict 0.05 K)."""
    cut = PREAMBLE_SLOTS * GRID.m
    if steady_K.shape != handoff_K.shape or ref_raw.shape[1:] != steady_K.shape:
        raise ValueError("steady or handoff vector does not match the reference sites")
    at_handoff = np.abs(ref_raw[cut - 1] - handoff_K)
    after = np.abs(ref_raw[cut - 1:] - steady_K)
    handoff_max = round(float(at_handoff.max()), 12)
    after_max = round(float(after.max()), 12)
    row, site = np.unravel_index(int(after.argmax()), after.shape)
    return {
        "handoff_max_abs_K": handoff_max, "handoff_site": int(at_handoff.argmax()),
        "after_max_abs_K": after_max, "after_row_zero_based": int(cut - 1 + row), "after_site": int(site),
        "limit_K_strict": ABSOLUTE_LIMIT_K, "pass": max(handoff_max, after_max) < ABSOLUTE_LIMIT_K,
    }


def ratio(num, den):
    den = float(np.linalg.norm(den))
    value = float(np.linalg.norm(num)) / den if den > 0 and np.isfinite(den) else float("nan")
    return value if np.isfinite(value) else float("nan")


def pooled_and_by_direction(fn, dirs):
    """fn(column_index_list) -> value; pooled over all scored directions, then each alone."""
    cols = list(range(len(dirs)))
    return {"pooled": fn(cols), "by_direction": {str(d): fn([i]) for i, d in enumerate(dirs)}}


def within(scores, limit, *, per_direction=True, strict=False):
    values = [scores["pooled"], *(scores["by_direction"].values() if per_direction else ())]
    ok = (lambda v: v < limit) if strict else (lambda v: v <= limit)
    return all(np.isfinite(v) and ok(v) for v in values)


def tail(h, N, cols):
    h = h[:N, :, cols]
    return ratio(h[N - TAIL_LAGS:], h)


def convergence(h, short, long, cols):
    g_short = h[:short, :, cols].sum(axis=0)
    return ratio(h[:long, :, cols].sum(axis=0) - g_short, g_short)


def plant_checks(plant, R, q, dirs):
    """Model-to-system checks for one plant: gain agreement, plateau and prediction residuals."""
    dirs = list(dirs)
    step_model = plant.markov(STEP_SLOTS).cumsum(axis=0)[:, :, dirs]
    h_model = plant.markov(max(AGREEMENT_HORIZONS + MODEL_CONVERGENCE[0]))[:, :, dirs]
    S = R / q
    h_sys = markov_from_steps(S)
    window = S[-WINDOW:]
    g_plateau = window.mean(axis=0)
    g_model = plant.steady_gain()[:, dirs]
    predicted = step_model * q
    resid = predicted - R
    out = {
        "agreement": {str(N): pooled_and_by_direction(
            lambda c, N=N: ratio(h_model[:N, :, c].sum(axis=0) - h_sys[:N, :, c].sum(axis=0),
                                 h_sys[:N, :, c].sum(axis=0)), dirs) for N in AGREEMENT_HORIZONS},
        "settled_gain": pooled_and_by_direction(lambda c: ratio(g_model[:, c] - g_plateau[:, c], g_plateau[:, c]),
                                                dirs),
        "rmse_final_K": pooled_and_by_direction(lambda c: floor.rms(resid[-WINDOW:, :, c]), dirs),
        "rmse_post_5ms_K": pooled_and_by_direction(lambda c: floor.rms(resid[POST_5MS:, :, c]), dirs),
    }
    out["agreement_pass"] = all(within(s, LIMIT_REL) for s in out["agreement"].values())
    out["settled_gain_pass"] = within(out["settled_gain"], LIMIT_REL)
    out["rmse_final_pass"] = within(out["rmse_final_K"], LIMIT_K)
    out["rmse_post_5ms_pass"] = within(out["rmse_post_5ms_K"], LIMIT_K)
    return out, h_model


def score(R, q, dirs, full, reduced):
    """All deck checks on the directions present. R (STEP_SLOTS, sites, n_dirs) in K, q (n_dirs,) signed."""
    R = np.asarray(R, float)
    q = np.asarray(q, float)
    if R.shape[0] != STEP_SLOTS or R.shape[2] != len(dirs) or q.shape != (len(dirs),) or np.any(q == 0):
        raise ValueError("deck response, directions and signed steps disagree")
    if not np.isfinite(R).all():
        raise ValueError("deck response has nonfinite samples: the unit is invalid, not a failed check")
    S = R / q
    h_sys = markov_from_steps(S)
    window_R = R[-WINDOW:]
    half = WINDOW // 2
    window_S = S[-WINDOW:]
    signal = {str(d): float(floor.rms(window_R[:, :, i].mean(axis=0))) for i, d in enumerate(dirs)}
    drift = pooled_and_by_direction(
        lambda c: ratio(window_S[half:, :, c].mean(axis=0) - window_S[:half, :, c].mean(axis=0),
                        window_S[:half, :, c].mean(axis=0)), dirs)
    model, h_model = plant_checks(full, R, q, dirs)
    control, _ = plant_checks(reduced, R, q, dirs)
    system = {
        "tail": {str(N): pooled_and_by_direction(lambda c, N=N: tail(h_sys, N, c), dirs) for N in TAIL_HORIZONS},
        "convergence": {f"{a}/{b}": pooled_and_by_direction(lambda c, a=a, b=b: convergence(h_sys, a, b, c), dirs)
                        for a, b in (*SYS_CONVERGENCE, (192, 384))},  # 192/384 reported only
    }
    model_decay = {
        "tail": {str(N): pooled_and_by_direction(lambda c, N=N: tail(h_model, N, c), dirs) for N in TAIL_HORIZONS},
        "convergence": {f"{a}/{b}": pooled_and_by_direction(lambda c, a=a, b=b: convergence(h_model, a, b, c), dirs)
                        for a, b in MODEL_CONVERGENCE},
    }
    checks = {
        "signal": all(v >= SIGNAL_MIN_K for v in signal.values()),
        "plateau_drift": within(drift, LIMIT_REL),
        "system_tail": all(within(s, LIMIT_REL, per_direction=False, strict=True) for s in system["tail"].values()),
        "system_convergence": all(within(system["convergence"][f"{a}/{b}"], LIMIT_REL, per_direction=False)
                                  for a, b in SYS_CONVERGENCE),
        "model_tail": all(within(s, LIMIT_REL, per_direction=False, strict=True)
                          for s in model_decay["tail"].values()),
        "model_convergence": all(within(s, LIMIT_REL, per_direction=False)
                                 for s in model_decay["convergence"].values()),
        "model_agreement": model["agreement_pass"],
        "model_settled_gain": model["settled_gain_pass"],
        "model_rmse_final": model["rmse_final_pass"],
        "model_rmse_post_5ms": model["rmse_post_5ms_pass"],
    }
    # Measured denominators (first plateau half, measured gains, plateau gain) must exist: a NaN ratio there means
    # the measured evidence cannot score, which is invalidity, not a threshold miss.
    measured_ratios = [drift, *model["agreement"].values(), model["settled_gain"]]
    denominators_ok = all(np.isfinite(v) for s in measured_ratios for v in (s["pooled"], *s["by_direction"].values()))
    measured_valid = checks["signal"] and checks["plateau_drift"] and denominators_ok
    control_fails = not (control["settled_gain_pass"] and control["rmse_final_pass"])
    return {
        "directions": list(dirs),
        "signal_rms_K": signal, "plateau_drift": drift,
        "system": system, "model_decay": model_decay, "model": model, "control": control,
        "checks": checks,
        "measured_valid": measured_valid, "measured_denominators_ok": denominators_ok,
        "control_fails": bool(measured_valid and control_fails),
        "deck_pass": bool(measured_valid and all(checks.values())),
    }


def pilot_verdict(scored, absolute, cost_ok):
    """Pilot veto: proceed only if the reference baseline, the deck checks and the control miss all hold."""
    reasons = [name for name, ok in (("absolute_baseline", absolute["pass"]), ("deck_checks", scored["deck_pass"]),
                                     ("control_did_not_fail", scored["control_fails"]), ("cost", cost_ok)) if not ok]
    return {"proceed": not reasons, "reasons": reasons}
