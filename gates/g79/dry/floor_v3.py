"""G79 floor v3 / v3b on the frozen four-mode modal plant (Amendments 1, 2 & 4, step-deck.md).

Reuses `floor.py` (truth loading, warm preparation, paired observation draws, scoring, bootstrap),
`deck_solve.load_freeze`, `deck_v2.load_stimulus_traces`, `direct_probe`, and `opentsense.estimate.dynamic`.
Kept separate from `floor.py` so `floor.py`'s SHA-256 (pinned by `step-deck-v1/plan.json`, `stim-v1`,
and `floor-v2.json`) stays unchanged.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import platform
import sys
from dataclasses import replace
from math import isfinite, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from scipy import __version__ as scipy_version
from scipy import stats

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import cost, deck_solve, deck_v2, direct_probe, floor, truth
from opentsense import manifest
from opentsense.estimate.dynamic import (
    KalmanEstimator,
    QuasiStaticEstimator,
    _gaussian_update,
    _rows,
    _slots,
)

GRID = floor.GRID
V3_TAUS_S = (0.00025, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.04, 0.08, 0.16, 0.32)
V3_QS_SIGMA_K = (0.05, 0.1, 0.3, 1.0, 3.0, 6.0, 10.0, 30.0, 100.0, 300.0, 1000.0)
RAIL_ONLY_SIGMA = "inf"
V3B_QS_SIGMA_K = (*V3_QS_SIGMA_K, RAIL_ONLY_SIGMA)
DIAG_MAX_LAG = 50  # 25 ms on the 0.5 ms slot grid (step-deck.md)
DIAG_ALPHA = 0.01
PARSIMONY_MARGIN_K = 0.01  # one tenth of SENSOR_STD_K (step-deck.md)
PARITY_RTOL = 1e-9
PARITY_ATOL = 1e-15


class RailOnlyEstimator:
    """Exact sigma_T -> inf closed endpoint for QS (Amendment 4): temperature has zero weight, rail unchanged."""

    def __init__(self, plant, prior, rail_rows):
        if rail_rows is None:
            raise ValueError("RailOnlyEstimator requires rail_rows")
        self.prior = prior
        self.sigma_T = float("inf")
        self.n_temp = len(plant.C)
        self.H_temp = np.empty((0, len(prior.mu)), dtype=float)
        self.H_rail = np.asarray(rail_rows, float) @ prior.D

    def _validate(self, Y, rail, rail_std):
        Y = np.asarray(Y, float)
        if Y.ndim != 2 or Y.shape[1] != self.n_temp or not np.all(np.isfinite(Y)):
            raise ValueError(f"readings must be a finite (K, {self.n_temp}) array")
        if rail is None or rail_std is None:
            raise ValueError("RailOnlyEstimator requires rail and rail_std")
        rail, rail_std = np.asarray(rail, float), np.asarray(rail_std, float)
        q = len(self.H_rail)
        if rail.shape != (len(Y), q) or rail_std.shape != rail.shape or not (
            np.all(np.isfinite(rail)) and np.all(np.isfinite(rail_std)) and np.all(rail_std > 0)
        ):
            raise ValueError(f"rail and rail_std must be finite ({len(Y)}, {q}) arrays, with rail_std > 0")
        return rail, rail_std

    def run(self, Y, rail=None, rail_std=None, x0=None):
        """Coefficient estimates (K, m) conditioned on rail observations only (temperature ignored)."""
        rail, rail_std = self._validate(Y, rail, rail_std)
        return np.array([
            _gaussian_update(self.prior.mu, self.prior.S, self.H_rail, rail[k], rail_std[k] ** 2)[0]
            for k in range(len(rail))
        ])


def make_qs_estimator(plant, prior, sigma, rail_rows):
    """Build QuasiStaticEstimator for finite sigma_T, or exact RailOnlyEstimator for sigma = inf."""
    if sigma == RAIL_ONLY_SIGMA or (isinstance(sigma, float) and np.isinf(sigma)):
        return RailOnlyEstimator(plant, prior, rail_rows)
    return QuasiStaticEstimator(plant, prior, sigma, rail_rows)


def _pearson_centered(x, y):
    if x.size < 2 or float(np.min(x)) == float(np.max(x)) or float(np.min(y)) == float(np.max(y)):
        return None
    xc = x - x.mean()
    yc = y - y.mean()
    nx, ny = float(np.linalg.norm(xc)), float(np.linalg.norm(yc))
    if nx == 0.0 or ny == 0.0 or not (isfinite(nx) and isfinite(ny)):
        return None
    r = float(np.dot(xc, yc) / (nx * ny))
    return r if isfinite(r) else None


def cal_residual_diagnostics(plant, coeffs, clean, cal_programs, *, max_lag=DIAG_MAX_LAG, alpha=DIAG_ALPHA):
    """L87 cal residual autocorrelation (lags 1..max_lag) and input correlation (lags 0..max_lag) on full workloads."""
    ac_entries, ic_entries = [], []
    ac_unavail = ic_unavail = 0
    for p in cal_programs:
        u = np.asarray(coeffs[p], dtype=np.float64)
        e = np.asarray(clean[p], dtype=np.float64) - plant.simulate(u)  # observed minus predicted
        n_slots, n_sites = e.shape
        n_inputs = u.shape[1]
        for s in range(n_sites):
            es = e[:, s]
            for lag in range(1, min(max_lag, n_slots - 2) + 1):
                r = _pearson_centered(es[lag:], es[:-lag])
                if r is None:
                    ac_unavail += 1
                else:
                    ac_entries.append((p, s, None, lag, n_slots - lag, r))
            for j in range(n_inputs):
                uj = u[:, j]
                for lag in range(min(max_lag, n_slots - 3) + 1):
                    r = _pearson_centered(es[lag:], uj[: n_slots - lag])
                    if r is None:
                        ic_unavail += 1
                    else:
                        ic_entries.append((p, s, j, lag, n_slots - lag, r))

    m_total = len(ac_entries) + len(ic_entries)
    alpha_half = alpha / (2 * m_total) if m_total > 0 else None
    z_crit = float(stats.norm.isf(alpha_half)) if alpha_half is not None else None
    t_cache = {}

    def _ic_band(n):
        if n not in t_cache:
            t_val = float(stats.t.isf(alpha_half, df=n - 2))
            t_cache[n] = float(t_val / sqrt(t_val**2 + n - 2))
        return t_cache[n]

    def _summarize(entries, band_for_n):
        by_prog = {}
        overall_max = None
        total_exc = 0
        bands = []
        for p in cal_programs:
            sub = [row for row in entries if row[0] == p]
            exc = 0
            best = None
            rs = []
            for _, s, j, lag, n, r in sub:
                b = band_for_n(n)
                bands.append(b)
                rs.append(r)
                exceeded = abs(r) > b
                if exceeded:
                    exc += 1
                if best is None or abs(r) > abs(best["r"]):
                    best = {"r": r, "program": p, "site": s, "lag": lag, "n": n, "band": b, "exceeded": exceeded}
                    if j is not None:
                        best["input"] = j
            total_exc += exc
            if best is not None and (overall_max is None or abs(best["r"]) > abs(overall_max["r"])):
                overall_max = best
            by_prog[p] = {
                "computable": len(sub),
                "exceedances": exc,
                "min_r": min(rs) if rs else None,
                "max_r": max(rs) if rs else None,
                "max_abs": best,
            }
        return {
            "computable": len(entries),
            "exceedances": total_exc,
            "band_range": [min(bands), max(bands)] if bands else None,
            "max_abs": overall_max,
            "by_program": by_prog,
        }

    ac_sum = _summarize(ac_entries, lambda n: float(z_crit / sqrt(n)))
    ic_sum = _summarize(ic_entries, _ic_band)
    return {
        "max_lag": max_lag,
        "family_alpha": alpha,
        "computable_M": m_total,
        "bonferroni_two_sided_alpha": (alpha / m_total) if m_total > 0 else None,
        "unavailable": {"total": ac_unavail + ic_unavail, "autocorr": ac_unavail, "input_corr": ic_unavail},
        "autocorr": {**ac_sum, "unavailable": ac_unavail},
        "input_corr": {**ic_sum, "unavailable": ic_unavail},
        "total_exceedances": ac_sum["exceedances"] + ic_sum["exceedances"],
        "vetoes_adequacy": False,
    }


def modal_parsimony(train_traces, cal_traces, full_plant, poles_4, tau1_s, *, extra_readout_traces=None):
    """Compare four-mode and five-mode (+tau1/2) banks on clean cal workloads and conditional real-train LOO."""
    extra = list(extra_readout_traces) if extra_readout_traces else []
    poles_5 = (poles_4[0], poles_4[1], poles_4[2], tau1_s / 2.0, poles_4[3])
    train_progs = sorted(train_traces)
    cal_progs = sorted(cal_traces)
    plant_5 = direct_probe.fit_plant([train_traces[p] for p in train_progs] + extra, poles_5, GRID.dt)

    def _pooled_and_by_prog(resids):
        pooled = float(floor.rms(np.concatenate([resids[p] for p in sorted(resids)])))
        by_p = {p: float(floor.rms(resids[p])) for p in sorted(resids)}
        return pooled, by_p

    cal_p4, cal_by4 = _pooled_and_by_prog({p: full_plant.simulate(u) - y for p, (u, y) in cal_traces.items()})
    cal_p5, cal_by5 = _pooled_and_by_prog({p: plant_5.simulate(u) - y for p, (u, y) in cal_traces.items()})

    loo_r4, loo_r5 = {}, {}
    for p in train_progs:
        fit_list = [train_traces[q] for q in train_progs if q != p] + extra
        u, y = train_traces[p]
        loo_r4[p] = direct_probe.fit_plant(fit_list, poles_4, GRID.dt).simulate(u) - y
        loo_r5[p] = direct_probe.fit_plant(fit_list, poles_5, GRID.dt).simulate(u) - y
    loo_p4, loo_by4 = _pooled_and_by_prog(loo_r4)
    loo_p5, loo_by5 = _pooled_and_by_prog(loo_r5)

    cal_imp, loo_imp = cal_p4 - cal_p5, loo_p4 - loo_p5
    return {
        "poles_4_s": [float(v) for v in poles_4],
        "poles_5_s": [float(v) for v in poles_5],
        "margin_K": PARSIMONY_MARGIN_K,
        "cal_pooled_rmse_4_K": cal_p4,
        "cal_pooled_rmse_5_K": cal_p5,
        "cal_improvement_K": cal_imp,
        "cal_diff_by_program_K": {p: cal_by4[p] - cal_by5[p] for p in cal_progs},
        "loo_pooled_rmse_4_K": loo_p4,
        "loo_pooled_rmse_5_K": loo_p5,
        "loo_improvement_K": loo_imp,
        "loo_rmse_4_by_program_K": loo_by4,
        "loo_rmse_5_by_program_K": loo_by5,
        "loo_diff_by_program_K": {p: loo_by4[p] - loo_by5[p] for p in train_progs},
        "not_parsimonious": bool(cal_imp > PARSIMONY_MARGIN_K or loo_imp > PARSIMONY_MARGIN_K),
        "extra_readout_trace_count": len(extra),
    }


def _quad_form(vec, cov):
    if not (np.all(np.isfinite(vec)) and np.all(np.isfinite(cov))):
        return None
    sym = 0.5 * (cov + cov.T)
    try:
        chol = np.linalg.cholesky(sym)
    except np.linalg.LinAlgError:
        return None
    sol = np.linalg.solve(chol, vec)
    val = float(sol @ sol)
    return val if isfinite(val) and val >= 0 else None


def _run_arm_consistency(estimator, observed, c_true, mask, *, rtol=PARITY_RTOL, atol=PARITY_ATOL):
    """Per-slot NIS and NEES on scored slots, asserting posterior parity with `estimator.run(*observed)`."""
    Y, rail, rail_std = observed
    nis_vals, nees_vals = [], []
    n_slots = len(Y)
    m = len(estimator.prior.mu)
    c_hat_all = np.empty((n_slots, m), dtype=np.float64)
    if isinstance(estimator, KalmanEstimator):
        H = _rows(estimator.H_temp, estimator.H_rail, rail)
        p = len(estimator.H_temp)
        q = len(H) - p
        obs_dim = len(H)
        n = estimator.n
        z = np.r_[np.zeros(n), estimator.prior.mu]
        P = np.zeros((len(z), len(z)))
        P[n:, n:] = estimator.prior.S
        for k, (obs, var) in enumerate(_slots(Y, p, estimator.sigma_T, rail, q, rail_std)):
            z_pred = estimator.F @ z + estimator.const
            P_pred = estimator.F @ P @ estimator.F.T + estimator.Q
            Sy = H @ P_pred @ H.T + np.diag(var)
            nu = obs - H @ z_pred
            z, P = _gaussian_update(z_pred, P_pred, H, obs, var)
            c_hat_all[k] = z[n:]
            if mask[k]:
                nis_vals.append(_quad_form(nu, Sy))
                nees_vals.append(_quad_form(z[n:] - c_true[k], P[n:, n:]))
    elif isinstance(estimator, RailOnlyEstimator):
        rail_arr, rail_std_arr = estimator._validate(Y, rail, rail_std)
        H = estimator.H_rail
        obs_dim = len(H)
        mu, S = estimator.prior.mu, estimator.prior.S
        for k in range(n_slots):
            var = rail_std_arr[k] ** 2
            Sy = H @ S @ H.T + np.diag(var)
            nu = rail_arr[k] - H @ mu
            c_hat, P_cc = _gaussian_update(mu, S, H, rail_arr[k], var)
            c_hat_all[k] = c_hat
            if mask[k]:
                nis_vals.append(_quad_form(nu, Sy))
                nees_vals.append(_quad_form(c_hat - c_true[k], P_cc))
    else:
        H = _rows(estimator.H_temp, estimator.H_rail, rail)
        p = len(estimator.H_temp)
        q = len(H) - p
        obs_dim = len(H)
        mu, S = estimator.prior.mu, estimator.prior.S
        for k, (obs, var) in enumerate(_slots(Y, p, estimator.sigma_T, rail, q, rail_std)):
            Sy = H @ S @ H.T + np.diag(var)
            nu = obs - H @ mu
            c_hat, P_cc = _gaussian_update(mu, S, H, obs, var)
            c_hat_all[k] = c_hat
            if mask[k]:
                nis_vals.append(_quad_form(nu, Sy))
                nees_vals.append(_quad_form(c_hat - c_true[k], P_cc))

    ref_c = np.asarray(estimator.run(*observed), dtype=np.float64)
    if ref_c.shape != c_hat_all.shape or not np.all(np.isfinite(ref_c)):
        raise RuntimeError(f"consistency parity mismatch for {type(estimator).__name__}: invalid ref shape {ref_c.shape}")
    diff = np.abs(c_hat_all - ref_c)
    max_abs = float(np.max(diff))
    nz = np.abs(ref_c) > 0
    max_rel = float(np.max(diff[nz] / np.abs(ref_c[nz]))) if np.any(nz) else (0.0 if max_abs == 0.0 else float("inf"))
    if not np.allclose(c_hat_all, ref_c, rtol=rtol, atol=atol):
        raise RuntimeError(
            f"consistency parity mismatch for {type(estimator).__name__}: "
            f"max_abs={max_abs:.3e}, max_rel={max_rel:.3e} (rtol={rtol}, atol={atol})"
        )
    parity = {"max_abs_coeff_diff": max_abs, "max_rel_coeff_diff": max_rel, "obs_dim": obs_dim}
    return nis_vals, nees_vals, parity


def _summarize_chi2(by_program, dim_d, n_seeds):
    lo_1, hi_1 = float(stats.chi2.ppf(0.025, df=dim_d)), float(stats.chi2.ppf(0.975, df=dim_d))
    lo_m = float(stats.chi2.ppf(0.025, df=n_seeds * dim_d) / n_seeds)
    hi_m = float(stats.chi2.ppf(0.975, df=n_seeds * dim_d) / n_seeds)

    def _stats(vals, lo, hi, unavail):
        if not vals:
            return {"count": 0, "unavailable": unavail, "mean": None, "median": None,
                    "in_band_fraction": None, "below_band_fraction": None, "above_band_fraction": None}
        a = np.asarray(vals, dtype=np.float64)
        return {
            "count": int(a.size),
            "unavailable": int(unavail),
            "mean": float(a.mean()),
            "median": float(np.median(a)),
            "in_band_fraction": float(np.mean((a >= lo) & (a <= hi))),
            "below_band_fraction": float(np.mean(a < lo)),
            "above_band_fraction": float(np.mean(a > hi)),
        }

    per_prog = {}
    all_ind, all_mean = [], []
    all_ind_u = all_mean_u = 0
    for p, seed_rows in by_program.items():
        ind = [v for row in seed_rows for v in row if v is not None]
        ind_u = sum(v is None for row in seed_rows for v in row)
        n_slots = len(seed_rows[0]) if seed_rows else 0
        slot_means, mean_u = [], 0
        for s in range(n_slots):
            col = [row[s] for row in seed_rows]
            if len(col) == n_seeds and all(v is not None for v in col):
                slot_means.append(float(np.mean(col)))
            else:
                mean_u += 1
        all_ind.extend(ind)
        all_mean.extend(slot_means)
        all_ind_u += ind_u
        all_mean_u += mean_u
        per_prog[p] = {
            "individual": _stats(ind, lo_1, hi_1, ind_u),
            "slot_mean_over_seeds": _stats(slot_means, lo_m, hi_m, mean_u),
        }
    return {
        "dimension_d": dim_d,
        "seeds": n_seeds,
        "band_95_individual": [lo_1, hi_1],
        "band_95_slot_mean": [lo_m, hi_m],
        "pooled": {
            "individual": _stats(all_ind, lo_1, hi_1, all_ind_u),
            "slot_mean_over_seeds": _stats(all_mean, lo_m, hi_m, all_mean_u),
        },
        "by_program": per_prog,
    }


def _arm_rmse_summary(pairs):
    by_prog = {}
    for p, rows in pairs.items():
        qs = np.array([r["quasi_static_RMSE_W_per_bin"] for r in rows], dtype=np.float64)
        kal = np.array([r["kalman_RMSE_W_per_bin"] for r in rows], dtype=np.float64)
        by_prog[p] = {
            "quasi_static_mean_W_per_bin": float(qs.mean()),
            "quasi_static_sd_W_per_bin": float(qs.std(ddof=1)) if qs.size > 1 else 0.0,
            "kalman_mean_W_per_bin": float(kal.mean()),
            "kalman_sd_W_per_bin": float(kal.std(ddof=1)) if kal.size > 1 else 0.0,
        }
    return {
        "by_program": by_prog,
        "pooled_equal_program_weight_W_per_bin": {
            "quasi_static": float(np.mean([v["quasi_static_mean_W_per_bin"] for v in by_prog.values()])),
            "kalman": float(np.mean([v["kalman_mean_W_per_bin"] for v in by_prog.values()])),
        },
    }


def _summarize_chi2_by_dim(by_program, dim_by_program, n_seeds):
    dims = sorted(set(dim_by_program.values()))
    if len(dims) == 1:
        return _summarize_chi2(by_program, dims[0], n_seeds)
    per_prog = {}
    for p in by_program:
        single = _summarize_chi2({p: by_program[p]}, dim_by_program[p], n_seeds)
        per_prog[p] = {
            "dimension_d": dim_by_program[p],
            "band_95_individual": single["band_95_individual"],
            "band_95_slot_mean": single["band_95_slot_mean"],
            **single["by_program"][p],
        }
    pooled_by_dim = {
        str(d): _summarize_chi2({p: by_program[p] for p in by_program if dim_by_program[p] == d}, d, n_seeds)
        for d in dims
    }
    return {
        "dimension_d_by_program": dim_by_program,
        "seeds": n_seeds,
        "pooled_by_dimension": pooled_by_dim,
        "by_program": per_prog,
        "note": "Programs with different observation dimensions (finite sigma_T vs rail-only) are scored against "
                "their own chi-square degrees of freedom and pooled only within equal dimension.",
    }


def _grid_edges(selected_map, taus, qs_sigmas, *, allow_rail_only_endpoint=False):
    if allow_rail_only_endpoint and qs_sigmas[-1] != RAIL_ONLY_SIGMA:
        raise ValueError("closed rail-only endpoint requires RAIL_ONLY_SIGMA at the upper end of qs_sigmas")
    edges = {}
    for name, cfg in selected_map.items():
        hit = []
        if cfg["kalman_tau_s"] in (taus[0], taus[-1]):
            hit.append("kalman_tau_s")
        qs_val = cfg["quasi_static_effective_sigma_K"]
        if allow_rail_only_endpoint:
            # Amendment 4: sigma = inf is a closed endpoint for QS only; the lower edge still fails.
            if qs_val == qs_sigmas[0]:
                hit.append("quasi_static_effective_sigma_K")
        elif qs_val in (qs_sigmas[0], qs_sigmas[-1]):
            hit.append("quasi_static_effective_sigma_K")
        edges[name] = hit
    return edges


def run(plan, workloads, raw, ambient_K, frozen_plant, *, prefix=620, frozen_meta=None):
    """Run G79 floor v3b on a frozen modal plant, reporting both v3 (finite QS) and v3b (closed rail-only QS) grids."""
    if not prefix:
        raise ValueError("floor v3b requires a warm preamble (prefix > 0)")
    d = floor.prepare(plan, workloads, raw, ambient_K, prefix)
    train, cal, power, buried, rail_rows = d.train, d.cal, d.power, d.buried, d.rail_rows
    power_ref, rail_ref, stated, prior, coeffs = d.power_ref, d.rail_ref, d.stated, d.prior, d.coeffs
    split_signal, sensor_ref, signals, clean = d.split_signal, d.sensor_ref, d.signals, d.clean
    projection, training = d.projection, d.training
    meta = frozen_meta or {}
    taus = V3_TAUS_S
    sigmas_v3 = V3_QS_SIGMA_K
    sigmas_v3b = V3B_QS_SIGMA_K

    tune_obs = {p: [floor.observations(signals[p], workloads[p][1], stated, p, seed, rail_ref=rail_ref)
                    for seed in floor.TUNE_SEEDS] for p in cal}
    floor_obs = {p: {seed: floor.observations(signals[p], workloads[p][1], stated, p, seed, rail_ref=rail_ref)
                     for seed in floor.FLOOR_SEEDS} for p in cal}
    filters = {
        "kalman": [KalmanEstimator(frozen_plant, replace(prior, phi=float(np.exp(-GRID.dt / tau))),
                                   floor.SENSOR_STD_K, rail_rows) for tau in taus],
        "quasi_static": [make_qs_estimator(frozen_plant, prior, sigma, rail_rows) for sigma in sigmas_v3b],
    }
    tuning = {arm: {p: [float(np.mean([floor.arm_rmse(est, obs, power[p], buried, power_ref)
                                       for obs in tune_obs[p]]))
                        for est in estimators] for p in cal} for arm, estimators in filters.items()}

    train_rmse = direct_probe.prediction_rmse(frozen_plant, [training[p] for p in sorted(training)])
    cal_traces = {p: (coeffs[p], clean[p]) for p in cal}
    cal_pred_rmse = {p: direct_probe.prediction_rmse(frozen_plant, [cal_traces[p]]) for p in cal}
    parsimony, loo_ok = None, None
    if "poles_s" in meta and "tau1_s" in meta:
        parsimony = modal_parsimony(
            training,
            cal_traces,
            frozen_plant,
            tuple(meta["poles_s"]),
            float(meta["tau1_s"]),
            extra_readout_traces=meta.get("extra_readout_traces"),
        )
        loo_ok = all(v <= floor.SENSOR_STD_K for v in parsimony["loo_rmse_4_by_program_K"].values())

    cal_diag = cal_residual_diagnostics(frozen_plant, coeffs, clean, cal)
    coeff_dim = len(prior.mu)
    n_seeds = len(floor.FLOOR_SEEDS)

    def _evaluate_grid(qs_grid, *, allow_rail_only_endpoint):
        n_qs = len(qs_grid)

        def select(programs):
            i = int(np.argmin(np.mean([tuning["kalman"][p] for p in programs], axis=0)))
            j = int(np.argmin(np.mean([tuning["quasi_static"][p][:n_qs] for p in programs], axis=0)))
            return {"kalman_tau_s": taus[i], "quasi_static_effective_sigma_K": qs_grid[j]}

        folds = {p: {"tune_programs": [q for q in cal if q != p], **select([q for q in cal if q != p])} for p in cal}
        recipe = select(cal)
        grid_edges = _grid_edges({**folds, "all_cal": recipe}, taus, qs_grid,
                                 allow_rail_only_endpoint=allow_rail_only_endpoint)

        pairs, degraded, perturbed = {}, {}, {}
        nis_raw = {"kalman": {}, "quasi_static": {}}
        nees_raw = {"kalman": {}, "quasi_static": {}}
        obs_dim_by_prog = {"kalman": {}, "quasi_static": {}}
        parity_max_abs = {"kalman": 0.0, "quasi_static": 0.0}
        parity_max_rel = {"kalman": 0.0, "quasi_static": 0.0}
        parity_runs = {"kalman": 0, "quasi_static": 0}
        for p, config in folds.items():
            phi = float(np.exp(-GRID.dt / config["kalman_tau_s"]))
            kal = KalmanEstimator(frozen_plant, replace(prior, phi=phi), floor.SENSOR_STD_K, rail_rows)
            qs = make_qs_estimator(frozen_plant, prior, config["quasi_static_effective_sigma_K"], rail_rows)
            near = {f"tau_x{k}": KalmanEstimator(frozen_plant, replace(prior, phi=float(np.exp(
                        -GRID.dt / (k * config["kalman_tau_s"])))), floor.SENSOR_STD_K, rail_rows) for k in (0.5, 2)}
            pairs[p], degraded[p] = [], []
            nis_raw["kalman"][p], nees_raw["kalman"][p] = [], []
            nis_raw["quasi_static"][p], nees_raw["quasi_static"][p] = [], []
            mask = floor.score_rows(len(power[p]))
            for name in near:
                perturbed.setdefault(name, {})[p] = []
            for seed in floor.FLOOR_SEEDS:
                obs = floor_obs[p][seed]
                comparison = floor.paired_scores(qs, kal, obs, power[p], buried, power_ref)
                pairs[p].append({"seed": seed, **comparison})
                zero = float(floor.rms(power[p][mask, buried]))
                degraded[p].append(floor.pair(comparison["quasi_static_RMSE_W_per_bin"], zero))
                for name, est in near.items():
                    perturbed[name][p].append(floor.pair(comparison["quasi_static_RMSE_W_per_bin"],
                                                         floor.arm_rmse(est, obs, power[p], buried, power_ref)))
                k_nis, k_nees, k_par = _run_arm_consistency(kal, obs, coeffs[p], mask)
                q_nis, q_nees, q_par = _run_arm_consistency(qs, obs, coeffs[p], mask)
                nis_raw["kalman"][p].append(k_nis)
                nees_raw["kalman"][p].append(k_nees)
                nis_raw["quasi_static"][p].append(q_nis)
                nees_raw["quasi_static"][p].append(q_nees)
                obs_dim_by_prog["kalman"][p] = k_par["obs_dim"]
                obs_dim_by_prog["quasi_static"][p] = q_par["obs_dim"]
                for arm, par in (("kalman", k_par), ("quasi_static", q_par)):
                    parity_max_abs[arm] = max(parity_max_abs[arm], par["max_abs_coeff_diff"])
                    parity_max_rel[arm] = max(parity_max_rel[arm], par["max_rel_coeff_diff"])
                    parity_runs[arm] += 1

        summary, control = floor.summarize(pairs), floor.summarize(degraded)
        near_miss = {name: floor.summarize(rows) for name, rows in perturbed.items()}
        reverse = {p: [floor.pair(r["kalman_RMSE_W_per_bin"], r["quasi_static_RMSE_W_per_bin"]) for r in rows]
                   for p, rows in pairs.items()}
        swapped = floor.summarize(reverse)
        consistency = {
            arm: {
                "nis": _summarize_chi2_by_dim(nis_raw[arm], obs_dim_by_prog[arm], n_seeds),
                "nees": _summarize_chi2(nees_raw[arm], coeff_dim, n_seeds),
            }
            for arm in ("kalman", "quasi_static")
        }
        consistency["parity_check"] = {
            "rtol": PARITY_RTOL,
            "atol": PARITY_ATOL,
            "passed": True,
            "by_arm": {
                arm: {
                    "checked_runs": parity_runs[arm],
                    "max_abs_coeff_diff": parity_max_abs[arm],
                    "max_rel_coeff_diff": parity_max_rel[arm],
                }
                for arm in ("kalman", "quasi_static")
            },
        }
        checks = {
            "modal_train_rmse": train_rmse <= floor.SENSOR_STD_K,
            "settings_interior": not any(grid_edges.values()),
            **({"conditional_train_loo_rmse": loo_ok} if loo_ok is not None else {}),
        }
        adequacy = {
            "pass": all(checks.values()),
            "checks": checks,
            "modal_train_rmse_K": train_rmse,
            "cal_prediction_rmse_K_by_program": cal_pred_rmse,
            "prediction_rmse_limit_K": floor.SENSOR_STD_K,
            "grid_edges": grid_edges,
            "rail_only_endpoint_closed": allow_rail_only_endpoint,
            "note": "Independent step-deck v2 validation is recorded separately in step-deck-v2/deck_receipt.json.",
        }
        return {
            "quasi_static_effective_sigma_grid_K": list(qs_grid),
            "rail_only_endpoint_closed": allow_rail_only_endpoint,
            "held_out_from_tuning": folds,
            "recipe_selected_on_all_cal": recipe,
            "pairs_by_program": pairs,
            "arm_rmse_summary": _arm_rmse_summary(pairs),
            "noise_floor": summary,
            "L76": {
                "near_miss_kalman": near_miss,
                "zero_buried_wiring_check": control,
                "swapped_arms": swapped,
                "near_miss_fails_mean": {k: not v["mean_reaches_10pct"] for k, v in near_miss.items()},
                "near_miss_fails_rule": {k: not v["clears_dry_10pct_rule"] for k, v in near_miss.items()},
                "status": "open until a predeclared near-miss control fails; never shop for one",
            },
            "adequacy": adequacy,
            "comparison_interpretable": adequacy["pass"],
            "filter_consistency": consistency,
        }

    eval_v3 = _evaluate_grid(sigmas_v3, allow_rail_only_endpoint=False)
    eval_v3b = _evaluate_grid(sigmas_v3b, allow_rail_only_endpoint=True)
    scope = (
        "Floor v3b calibration floor on the frozen v2 four-mode plant (Amendments 1, 2 & 4). "
        "Quasi-static sigma grid includes the closed rail-only endpoint ('inf', evaluated as exact rail-only); "
        "Kalman tau keeps the strict interior check. Both v3 (finite QS) and v3b grids are reported side by side. "
        "Report-only; no bar fixed yet. Program bootstrap has four groups with fixed fold recipes."
    )
    if not eval_v3b["adequacy"]["pass"]:
        scope += " The v3b comparison is not interpretable because an adequacy check failed."

    return {
        "plant": {
            "states": len(frozen_plant.A),
            "inputs": frozen_plant.B.shape[1],
            "sites": len(frozen_plant.C),
            "spectral_radius": float(np.max(np.abs(np.linalg.eigvals(frozen_plant.A)))),
            "train_programs": train,
            "basis_rank": len(prior.mu),
            "basis_projection_RMSE_W_per_buried_bin": projection,
            **{k: v for k, v in meta.items() if k != "extra_readout_traces"},
        },
        "settings": {
            "temperature_noise_K": floor.SENSOR_STD_K,
            "sensor_tau_s": floor.SENSOR_TAU_S,
            "sensor_hold": "right-end row hold, carry sensor state from the warm preamble",
            "stated_rail_std_W": stated.tolist(),
            "tune_seeds": floor.TUNE_SEEDS,
            "floor_seeds": floor.FLOOR_SEEDS,
            "kalman_tau_grid_s": taus,
            "quasi_static_effective_sigma_grid_K": list(sigmas_v3b),
            "quasi_static_v3_finite_sigma_grid_K": list(sigmas_v3),
            "quasi_static_rail_only_endpoint_closed": True,
            "score_slot_end_strictly_after_s": cost.EARLY_S,
            "bar_pct": floor.BAR_PCT,
            "reduction_pct": "100 * (quasi_static_RMSE - kalman_RMSE) / quasi_static_RMSE per pair",
            "group_bootstrap_draws": 10000,
            "group_bootstrap_seed": 79,
            "preamble_slots": prefix,
            "preamble_rows": prefix * GRID.m,
            "power_reference_W_per_bin": power_ref.tolist(),
            "rail_reference_W": rail_ref.tolist(),
            "sensor_reference_rise_K": sensor_ref.tolist(),
            "handoff_sensor_max_deviation_K_by_program": {
                p: float(np.max(np.abs(start - sensor_ref))) for p, (start, _) in split_signal.items()
            },
        },
        "held_out_from_tuning": eval_v3b["held_out_from_tuning"],
        "tuning_RMSE_W_per_bin": tuning,
        "recipe_selected_on_all_cal": eval_v3b["recipe_selected_on_all_cal"],
        "scored_slots_by_program": {p: int(floor.score_rows(len(power[p])).sum()) for p in cal},
        "pairs_by_program": eval_v3b["pairs_by_program"],
        "arm_rmse_summary": eval_v3b["arm_rmse_summary"],
        "noise_floor": eval_v3b["noise_floor"],
        "L76": eval_v3b["L76"],
        "adequacy": eval_v3b["adequacy"],
        "comparison_interpretable": eval_v3b["comparison_interpretable"],
        "grid_comparison": {
            "v3": {k: v for k, v in eval_v3.items() if k != "pairs_by_program"},
            "v3b": {k: v for k, v in eval_v3b.items() if k != "pairs_by_program"},
        },
        "diagnostics": {
            "cal_residual": cal_diag,
            "modal_parsimony": parsimony,
            "filter_consistency": eval_v3b["filter_consistency"],
        },
        "step_sensitivity": {"available": False, "reason": "no matched warm 0.0625 ms truth", "preamble_slots": prefix},
        "scope": scope,
    }


def main(truth_dir, frozen_dir, out, *, preamble_ms=310):
    out = Path(out)
    if out.exists():
        raise FileExistsError(out)
    start = perf_counter()
    frozen_dir = Path(frozen_dir)
    plan, workloads, raw, ambient_K, pins = floor.load_truth(Path(truth_dir), preamble_ms)
    this = Path(__file__).resolve()
    dynamic = cost.ROOT / "opentsense/estimate/dynamic.py"
    pins.update({p: manifest.file_sha256(p) for p in (this, Path(floor.__file__).resolve(), dynamic)})

    control = floor.analytic_check()
    prefix = round(preamble_ms / (1000 * GRID.dt))
    freeze_doc, freeze_sha, full_plant, _, sref = deck_solve.load_freeze(frozen_dir)
    if freeze_doc.get("preamble_slots") != prefix:
        raise ValueError(f"frozen preamble_slots {freeze_doc.get('preamble_slots')} != {prefix}")
    d = floor.prepare(plan, workloads, raw, ambient_K, prefix)
    if not np.array_equal(d.sensor_ref, sref):
        raise ValueError("frozen sensor_ref differs from truth-v2 train sensor reference")
    if deck_solve.array_sha256(d.power_ref) != freeze_doc["p0_sha256"]:
        raise ValueError("frozen P0 SHA-256 differs from truth-v2 train mean")
    if deck_solve.array_sha256(d.prior.D) != freeze_doc["d_sha256"]:
        raise ValueError("frozen D SHA-256 differs from truth-v2 incremental prior")

    pins[frozen_dir / deck_solve.FREEZE_FILE] = freeze_sha
    pins[frozen_dir / deck_solve.PLANTS_FILE] = freeze_doc["plants_sha256"]
    extra_traces = None
    if freeze_doc.get("stimulus_dir"):
        stim_dir = cost.ROOT / freeze_doc["stimulus_dir"]
        _, _, stack, sites, _, _, _ = truth.load_batch()
        dies = tuple(die.name for die in stack.dies)
        stim_traces, stim_pins, _, _ = deck_v2.load_stimulus_traces(
            stim_dir,
            stack=stack,
            sites=sites,
            dies=dies,
            p0=d.power_ref,
            basis_d=d.prior.D,
            prior=d.prior,
            sensor_ref=d.sensor_ref,
        )
        pins.update(stim_pins)
        extra_traces = [stim_traces[name] for name in freeze_doc["stimulus_units"]]

    frozen_meta = {
        "frozen_dir": frozen_dir.resolve().relative_to(cost.ROOT).as_posix()
        if frozen_dir.resolve().is_relative_to(cost.ROOT)
        else frozen_dir.as_posix(),
        "freeze_sha256": freeze_sha,
        "plants_sha256": freeze_doc["plants_sha256"],
        "tau1_s": freeze_doc["tau1_s"],
        "poles_s": freeze_doc["poles_s"],
        "extra_readout_traces": extra_traces,
    }
    result = run(plan, workloads, raw, ambient_K, full_plant, prefix=prefix, frozen_meta=frozen_meta)
    result["analytic_control"] = control
    result["wall_s"] = perf_counter() - start
    truth.check_inputs(pins)
    result["inputs_sha256"] = {str(p): h for p, h in pins.items()}
    result["runtime"] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy_version,
        "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
    }
    result["complete"] = True
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".floor-v3-", dir=out.parent) as scratch:
        staged = Path(scratch) / out.name
        staged.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        os.link(staged, out)
    print(
        json.dumps(
            {
                "noise_floor": result["noise_floor"],
                "arm_rmse_summary": result["arm_rmse_summary"],
                "adequacy_pass": result["adequacy"]["pass"],
                "grid_edges": result["adequacy"]["grid_edges"],
                "wall_s": round(result["wall_s"], 2),
            },
            indent=2,
        )
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("truth", type=Path, help="completed truth-v2 directory")
    parser.add_argument("frozen_dir", type=Path, help="frozen modal plant directory (e.g. runs/step-deck-v2)")
    parser.add_argument("out", type=Path, help="new floor-v3 record JSON")
    parser.add_argument("--preamble-ms", type=int, choices=(310,), default=310)
    args = parser.parse_args()
    main(args.truth, args.frozen_dir, args.out, preamble_ms=args.preamble_ms)
