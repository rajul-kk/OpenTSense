"""G79 truth checkpoints and estimator controls with independent small traces."""

import numpy as np
import pytest

from gates.g79.dry import floor
from opentsense.estimate.dynamic import Plant, PowerPrior, era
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
