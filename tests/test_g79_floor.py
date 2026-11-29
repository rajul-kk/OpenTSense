"""G79 truth checkpoints and estimator controls with independent small traces."""

import numpy as np
import pytest
from scipy import stats

from gates.g79.dry import floor, floor_v3
from opentsense.estimate.dynamic import (
    KalmanEstimator,
    Plant,
    PowerPrior,
    QuasiStaticEstimator,
    era,
)
from opentsense.estimate.trace import sample_temperature


def test_train_trace_identification_recovers_the_known_lagged_plant():
    result = floor.analytic_check()
    assert result["row_end_max_abs_K"] < 1e-12
    assert result["prediction_max_abs_K"] < 1e-9
    assert result["steady_gain_max_abs_K_per_W"] < 1e-9


def test_input_and_site_order_survive_identification():
    plant = Plant(np.diag([0.6, 0.4]), np.array([[0.1, 0.7], [0.81, 0.23]]), np.eye(2))
    rng = np.random.default_rng(18)
    train = [rng.normal(size=(120, 2)), rng.normal(size=(130, 2))]
    h, report = floor.identify([(u, plant.simulate(u)) for u in train], horizon=48, ridge=0)
    assert report["excitation_rank"] == 96
    fitted = era(h, order=2, rows=8)
    pulse = np.zeros((15, 2))
    pulse[1, 1] = 1
    pulse[4, 0] = 2
    np.testing.assert_allclose(fitted.simulate(pulse), plant.simulate(pulse), atol=1e-9, rtol=0)


class Arm:
    def __init__(self, guess):
        self.guess = guess
        self.prior = PowerPrior(np.eye(2), np.zeros(2), np.eye(2), 0.9)

    def run(self, *observed):
        self.observed = observed
        return self.guess


def test_pair_uses_the_same_arrays_and_rail_noise_is_independent_of_temperature_noise():
    totals = np.tile([7.0, 1.1], (14, 1))
    rows = np.zeros((len(totals) * floor.GRID.m, 2))
    stated = np.array([0.14, 0.02])
    obs = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0])
    noiseless = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0], noisy=False)
    assert np.any(obs[0] != noiseless[0])
    np.testing.assert_array_equal(obs[1], noiseless[1])
    np.testing.assert_array_equal(obs[2], np.broadcast_to(stated, totals.shape))
    assert not np.array_equal(obs[1], floor.observations(rows, totals, stated, "cal-b", floor.FLOOR_SEEDS[0])[1])
    again = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0])
    for x, y in zip(obs, again, strict=True):
        np.testing.assert_array_equal(x, y)
    qs, kal = Arm(totals + 1), Arm(totals + 0.5)
    pair = floor.paired_scores(qs, kal, obs, totals, slice(1, None))
    assert all(q is k is o for q, k, o in zip(qs.observed, kal.observed, obs, strict=True))
    assert pair["reduction_pct"] == pytest.approx(50)


def test_degraded_arm_can_fail_the_ten_percent_mean_bar_with_positive_lower_bound():
    def summarize_reduction(kalman):
        return floor.summarize({p: [floor.pair(1, kalman), floor.pair(2, 2 * kalman)]
                                for p in ("cal-a", "cal-b")})

    assert summarize_reduction(0.89)["clears_dry_10pct_rule"]
    assert summarize_reduction(0.90)["clears_dry_10pct_rule"]
    degraded = summarize_reduction(0.91)
    assert degraded["lower_95_pct_program_bootstrap"] > 0
    assert not degraded["clears_dry_10pct_rule"]


def test_per_program_means_take_precedence_over_pooled_rmse():
    summary = floor.summarize({"a": [floor.pair(10, 7), floor.pair(10, 9)],
                               "b": [floor.pair(1, 1), floor.pair(1, 1)]})
    assert summary["program_means_pct"] == pytest.approx({"a": 20, "b": 0})
    assert summary["mean_reduction_pct"] == pytest.approx(10)
    assert summary["mean_reduction_W_per_bin"] == pytest.approx(1)


def test_score_excludes_t_at_5ms_and_uses_the_first_later_slot():
    power = np.zeros((12, 2))
    guess = np.full_like(power, 100.0)
    guess[10:, 1] = [3, 4]
    np.testing.assert_array_equal(np.flatnonzero(floor.score_rows(len(power))), [10, 11])
    assert floor.arm_rmse(Arm(guess), (), power, slice(1, None)) == pytest.approx(np.sqrt(12.5))


def test_mean_and_full_rule_flags_differ_and_absolute_bound_has_its_own_scale():
    # GF-1/GF-3: +25% mean with a negative lower bound reaches the mean but not the rule; watts may disagree in sign.
    summary = floor.summarize({"a": [floor.pair(1, 0.2), floor.pair(1, 0.2)], "b": [floor.pair(10, 10.5)] * 2,
                               "c": [floor.pair(1, 0.6)] * 2, "d": [floor.pair(10, 11)] * 2})
    assert summary["mean_reaches_10pct"] and not summary["clears_dry_10pct_rule"]
    assert summary["mean_reduction_pct"] > 0 > summary["mean_reduction_W_per_bin"]
    assert summary["lower_95_W_per_bin_program_bootstrap"] < 0



def test_preamble_lags_through_handoff_then_keeps_only_workload_rows():
    m = floor.GRID.m
    raw = np.r_[np.full((2 * m, 1), 10.0), np.full((3 * m, 1), 15.0)]
    handoff, signal = floor.workload_signal(raw, 3, 2)
    expected = 10 * (1 - np.exp(-2 * floor.GRID.dt / floor.SENSOR_TAU_S))
    np.testing.assert_allclose(handoff, [expected], atol=1e-13)
    y = sample_temperature(signal - handoff, floor.GRID, 3, 0, None)
    t = floor.GRID.sample_times(3)
    np.testing.assert_allclose(y[:, 0], (15 - expected) * (1 - np.exp(-t / floor.SENSOR_TAU_S)), atol=1e-13)
    with pytest.raises(ValueError, match="rows differ"):
        floor.workload_signal(raw[:-1], 3, 2)


def test_constant_top_prior_has_five_excited_directions_and_preserves_buried_rail():
    rng = np.random.default_rng(71)
    top = np.tile(np.arange(6, dtype=float) + 1, (100, 1))
    bot = np.column_stack([rng.uniform(1, 2, (100, 5)), np.ones(100)])
    power = np.column_stack([top, bot])
    p0 = power.mean(axis=0)
    rails = np.kron(np.eye(2), np.ones((1, 6)))
    prior = floor.incremental_prior(power, p0, rails)
    coefficients = prior.coefficients(power - p0)
    recovered = prior.powers(coefficients) + p0
    assert coefficients.shape == (100, 5)
    assert np.linalg.matrix_rank(coefficients) == 5
    np.testing.assert_array_equal(recovered[:, :6], top)
    np.testing.assert_allclose(recovered @ rails.T, power @ rails.T, rtol=0, atol=1e-13)


def test_rail_offset_is_removed_after_drawing_noise_at_absolute_power():
    totals = np.tile([7., 1.2], (12, 1))
    signal = np.zeros((len(totals) * floor.GRID.m, 1))
    stated, ref = 0.02 * totals[0], totals[0]
    absolute = floor.observations(signal, totals, stated, "cal-a", 61)
    increment = floor.observations(signal, totals, stated, "cal-a", 61, rail_ref=ref)
    np.testing.assert_array_equal(increment[0], absolute[0])
    np.testing.assert_array_equal(increment[1], absolute[1] - ref)
    np.testing.assert_array_equal(increment[2], absolute[2])
    assert np.any(increment[1])


@pytest.mark.parametrize("horizon,expected", [(16, False), (80, True)])
def test_adequacy_flags_a_short_horizon_on_the_same_known_plant(horizon, expected):
    known = Plant(np.array([[0.85]]), np.array([[0.1]]), np.array([[1.0]]))
    rng = np.random.default_rng(87)
    inputs = [rng.normal(size=(240, 1)) for _ in range(3)]
    train = {str(i): (u, known.simulate(u)) for i, u in enumerate(inputs)}
    h, fit = floor.identify(tuple(train.values()), horizon=horizon)
    plant = era(h, order=1, rows=min(16, horizon - 2))
    interior = {"order": 1, "kalman_tau_s": .002, "quasi_static_effective_sigma_K": 1.0}
    grids = {"order": (0, 1, 2), "kalman_tau_s": (.001, .002, .004),
             "quasi_static_effective_sigma_K": (.1, 1., 10.)}
    result = floor.adequacy_checks(train, h, fit, {1: plant}, {"all_cal": interior}, grids, long_horizon=120)
    assert result["pass"] is expected
    assert result["checks"]["fir_tail"] is expected
    assert result["checks"]["fir_train_rmse"]
    assert result["checks"]["era_train_rmse"]
    if expected:
        assert set(result["loo_era_rmse_K_by_order_program"][1]) == set(train)
        changed = floor.adequacy_checks(train, h, fit, {1: plant}, {
            "all_cal": interior, "fold": {**interior, "kalman_tau_s": .001},
        }, grids, long_horizon=120)
        assert not changed["pass"] and changed["grid_edges"]["fold"] == ["kalman_tau_s"]


def test_cal_residual_diagnostics_counts_bands_and_unavailable():
    plant = Plant(np.array([[0.8]]), np.array([[0.2]]), np.array([[1.0], [2.0]]))
    rng = np.random.default_rng(101)
    u = rng.normal(size=(80, 1))
    clean = plant.simulate(u)

    # Exact zero residual -> all correlations unavailable.
    zero = floor_v3.cal_residual_diagnostics(plant, {"p1": u}, {"p1": clean}, ["p1"], max_lag=10)
    assert zero["computable_M"] == 0 and zero["total_exceedances"] == 0 and zero["vetoes_adequacy"] is False

    # Structured residual -> exact M = 2*(10 autocorr + 11 input corr) = 42, bands match Bonferroni 99%.
    t = np.arange(80, dtype=float)[:, None]
    pert = 0.05 * np.sin(2 * np.pi * t / 12.0) + 0.02 * u
    diag = floor_v3.cal_residual_diagnostics(plant, {"p1": u}, {"p1": clean + pert}, ["p1"], max_lag=10)
    assert diag["computable_M"] == 42
    assert diag["unavailable"]["total"] == 0
    alpha_half = 0.01 / (2 * 42)
    z_crit = float(stats.norm.isf(alpha_half))
    assert diag["autocorr"]["band_range"][0] == pytest.approx(z_crit / np.sqrt(79), rel=1e-12)
    assert diag["autocorr"]["band_range"][1] == pytest.approx(z_crit / np.sqrt(70), rel=1e-12)
    assert diag["autocorr"]["exceedances"] > 0


def test_filter_consistency_nis_nees_and_modal_parsimony():
    # Known 1-input, 2-site plant with exact Gaussian observations -> NIS (d=3) and NEES (d=1) are finite and in range.
    plant = Plant(np.array([[0.85]]), np.array([[0.15]]), np.array([[1.0], [0.5]]))
    prior = PowerPrior(np.array([[0.0], [1.0]]), np.array([0.0]), np.array([[0.25]]), float(np.exp(-floor.GRID.dt / 0.02)))
    rail_rows = np.array([[1.0, 0.0], [0.0, 1.0]])
    kal = KalmanEstimator(plant, prior, 0.1, rail_rows)
    qs = QuasiStaticEstimator(plant, prior, 1.0, rail_rows)
    rng = np.random.default_rng(7)
    n_slots = 40
    c_true = rng.normal(0.0, 0.5, size=(n_slots, 1))
    y = plant.simulate(c_true) + rng.normal(0.0, 0.1, size=(n_slots, 2))
    rail = np.column_stack([rng.normal(0.0, 0.05, n_slots), c_true[:, 0] + rng.normal(0.0, 0.05, n_slots)])
    rail_std = np.full((n_slots, 2), 0.05)
    mask = np.arange(n_slots) >= 10
    k_nis, k_nees, k_par = floor_v3._run_arm_consistency(kal, (y, rail, rail_std), c_true, mask)
    q_nis, q_nees, q_par = floor_v3._run_arm_consistency(qs, (y, rail, rail_std), c_true, mask)
    assert k_par["max_abs_coeff_diff"] == 0.0 and q_par["max_abs_coeff_diff"] == 0.0
    assert k_par["obs_dim"] == 4 and q_par["obs_dim"] == 4
    assert len(k_nis) == len(k_nees) == len(q_nis) == len(q_nees) == 30
    assert all(v is not None and v >= 0 for v in k_nis + k_nees + q_nis + q_nees)
    summ = floor_v3._summarize_chi2({"cal-a": [k_nis, k_nis]}, dim_d=4, n_seeds=2)
    assert summ["band_95_individual"] == pytest.approx([stats.chi2.ppf(0.025, 4), stats.chi2.ppf(0.975, 4)])
    assert summ["band_95_slot_mean"] == pytest.approx([stats.chi2.ppf(0.025, 8) / 2, stats.chi2.ppf(0.975, 8) / 2])
    # Singular covariance returns None (unavailable) rather than raising.
    assert floor_v3._quad_form(np.ones(2), np.zeros((2, 2))) is None

    # Modal parsimony: 4-mode truth should be flagged parsimonious (not_parsimonious=False).
    poles_4 = (0.0005, 0.0025, 0.01, 0.04)
    a4 = np.exp(-floor.GRID.dt / np.asarray(poles_4))
    p4 = Plant(np.diag(a4), (1 - a4)[:, None], np.array([[0.2, 0.3, 0.4, 0.5]]))
    train_t = {f"tr{i}": (u := rng.normal(size=(120, 1)), p4.simulate(u)) for i in range(4)}
    cal_t = {"c0": (u := rng.normal(size=(120, 1)), p4.simulate(u))}
    pars = floor_v3.modal_parsimony(train_t, cal_t, p4, poles_4, 0.04)
    assert pars["not_parsimonious"] is False
    assert abs(pars["cal_improvement_K"]) < 1e-3


def test_frozen_plant_floor_v3_flags_grid_edge_and_computes_diagnostics():
    rng = np.random.default_rng(79)
    slots = 30
    prefix = 4
    plan, workloads, raw = {}, {}, {}
    plant = Plant(np.diag(np.repeat([0.5, 0.8], 5)), np.vstack([0.5 * np.eye(5), 0.2 * np.eye(5)]),
                  np.hstack([np.eye(5), 0.5 * np.eye(5)]))
    # Generate 2 train + 2 cal synthetic warm traces with fixed top die and rank-5 buried variation.
    for p, split in (("tr0", "train"), ("tr1", "train"), ("c0", "cal"), ("c1", "cal")):
        bot = rng.uniform(0.5, 1.5, size=(slots, 6))
        top_p = np.full((slots, 6), 1.0)
        plan[p] = {"split": split, "slots": slots}
        workloads[p] = ({"top": top_p, "bot": bot}, np.column_stack([top_p.sum(1), bot.sum(1)]))
    p_train = np.vstack([np.column_stack([workloads[p][0]["top"], workloads[p][0]["bot"]]) for p in ("tr0", "tr1")])
    p0 = p_train.mean(axis=0)
    rails = np.kron(np.eye(2), np.ones((1, 6)))
    prior = floor.incremental_prior(p_train, p0, rails)
    for p in plan:
        u = prior.coefficients(np.column_stack([workloads[p][0]["top"], workloads[p][0]["bot"]]) - p0)
        y_rows = np.repeat(plant.simulate(u), floor.GRID.m, axis=0)
        raw[p] = np.vstack([np.full((prefix * floor.GRID.m, 5), 300.0), 300.0 + y_rows])
    res = floor_v3.run(plan, workloads, raw, 300.0, plant, prefix=prefix,
                       frozen_meta={"poles_s": [0.0005, 0.0025, 0.01, 0.04], "tau1_s": 0.04})
    assert set(res["held_out_from_tuning"]) == {"c0", "c1"}
    assert set(res["diagnostics"]) == {"cal_residual", "modal_parsimony", "filter_consistency"}
    assert res["diagnostics"]["filter_consistency"]["kalman"]["nis"]["dimension_d"] == 7
    assert res["diagnostics"]["filter_consistency"]["kalman"]["nees"]["dimension_d"] == 5
    assert res["diagnostics"]["filter_consistency"]["parity_check"]["passed"] is True
    assert set(res["grid_comparison"]) == {"v3", "v3b"}
    assert "arm_rmse_summary" in res


def test_consistency_parity_fails_loudly_on_filter_divergence():
    plant = Plant(np.array([[0.85]]), np.array([[0.15]]), np.array([[1.0], [0.5]]))
    prior = PowerPrior(np.array([[0.0], [1.0]]), np.array([0.0]), np.array([[0.25]]), float(np.exp(-floor.GRID.dt / 0.02)))
    rail_rows = np.array([[1.0, 0.0], [0.0, 1.0]])
    rng = np.random.default_rng(19)
    n_slots = 20
    c_true = rng.normal(0.0, 0.5, size=(n_slots, 1))
    y = plant.simulate(c_true) + rng.normal(0.0, 0.1, size=(n_slots, 2))
    rail = np.column_stack([rng.normal(0.0, 0.05, n_slots), c_true[:, 0] + rng.normal(0.0, 0.05, n_slots)])
    rail_std = np.full((n_slots, 2), 0.05)
    mask = np.arange(n_slots) >= 5

    class DriftedKalman(KalmanEstimator):
        def run(self, *args, **kwargs):
            return super().run(*args, **kwargs) * (1.0 + 1e-6)

    exact = KalmanEstimator(plant, prior, 0.1, rail_rows)
    _, _, par = floor_v3._run_arm_consistency(exact, (y, rail, rail_std), c_true, mask)
    assert par["max_abs_coeff_diff"] == 0.0 and par["max_rel_coeff_diff"] == 0.0

    drifted = DriftedKalman(plant, prior, 0.1, rail_rows)
    with pytest.raises(RuntimeError, match="consistency parity mismatch"):
        floor_v3._run_arm_consistency(drifted, (y, rail, rail_std), c_true, mask)


def test_rail_only_endpoint_matches_infinite_sigma_and_interior_rules():
    plant = Plant(np.array([[0.85]]), np.array([[0.15]]), np.array([[1.0], [0.5]]))
    prior = PowerPrior(np.array([[0.0], [1.0]]), np.array([0.0]), np.array([[0.25]]), float(np.exp(-floor.GRID.dt / 0.02)))
    rail_rows = np.array([[1.0, 0.0], [0.0, 1.0]])
    rng = np.random.default_rng(23)
    n_slots = 25
    c_true = rng.normal(0.0, 0.5, size=(n_slots, 1))
    y = plant.simulate(c_true) + rng.normal(0.0, 0.1, size=(n_slots, 2))
    rail = np.column_stack([rng.normal(0.0, 0.05, n_slots), c_true[:, 0] + rng.normal(0.0, 0.05, n_slots)])
    rail_std = np.full((n_slots, 2), 0.05)

    ro = floor_v3.make_qs_estimator(plant, prior, floor_v3.RAIL_ONLY_SIGMA, rail_rows)
    assert isinstance(ro, floor_v3.RailOnlyEstimator)
    c_ro = ro.run(y, rail, rail_std)
    # Temperature readings carry strictly zero weight.
    np.testing.assert_array_equal(c_ro, ro.run(y + 1000.0, rail, rail_std))
    # Finite QS converges to exact rail-only as sigma_T -> inf.
    c_big = QuasiStaticEstimator(plant, prior, 1e7, rail_rows).run(y, rail, rail_std)
    np.testing.assert_allclose(c_ro, c_big, rtol=1e-9, atol=1e-12)
    # Consistency uses rail-only obs_dim = 2 and matches ro.run bit-for-bit.
    ro_nis, ro_nees, ro_par = floor_v3._run_arm_consistency(ro, (y, rail, rail_std), c_true, np.arange(n_slots) >= 5)
    assert ro_par["obs_dim"] == 2 and ro_par["max_abs_coeff_diff"] == 0.0 and len(ro_nis) == len(ro_nees) == 20

    # Interior rules (Amendment 4): "inf" is interior for QS under v3b only; lower QS edge and both tau edges still fail.
    sel = {
        "fold_inf": {"kalman_tau_s": 0.01, "quasi_static_effective_sigma_K": floor_v3.RAIL_ONLY_SIGMA},
        "fold_low_qs": {"kalman_tau_s": 0.01, "quasi_static_effective_sigma_K": floor_v3.V3B_QS_SIGMA_K[0]},
        "fold_hi_tau": {"kalman_tau_s": floor_v3.V3_TAUS_S[-1], "quasi_static_effective_sigma_K": 3.0},
        "fold_lo_tau": {"kalman_tau_s": floor_v3.V3_TAUS_S[0], "quasi_static_effective_sigma_K": 3.0},
    }
    edges_v3b = floor_v3._grid_edges(sel, floor_v3.V3_TAUS_S, floor_v3.V3B_QS_SIGMA_K, allow_rail_only_endpoint=True)
    assert edges_v3b == {
        "fold_inf": [],
        "fold_low_qs": ["quasi_static_effective_sigma_K"],
        "fold_hi_tau": ["kalman_tau_s"],
        "fold_lo_tau": ["kalman_tau_s"],
    }
    edges_v3 = floor_v3._grid_edges(
        {"fold_1000": {"kalman_tau_s": 0.01, "quasi_static_effective_sigma_K": 1000.0}},
        floor_v3.V3_TAUS_S,
        floor_v3.V3_QS_SIGMA_K,
        allow_rail_only_endpoint=False,
    )
    assert edges_v3 == {"fold_1000": ["quasi_static_effective_sigma_K"]}
