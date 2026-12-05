"""Unit tests for F46 dry probe conformal quantiles, group splits, and matched-violation guard."""
import math

import numpy as np
import pytest

from gates.f46.dry import probe
from opentsense.estimate.calibrate import conformal_q


def test_dwr_quantile_matches_conformal_q_for_singleton_groups_and_weights_unequal_groups():
    s = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0])
    g = np.arange(len(s))
    assert probe.dwr_quantile(s, g, 0.1) == conformal_q(s, 0.1)
    assert math.isinf(probe.dwr_quantile(s[:4], g[:4], 0.1))          # K=4 < (1-0.1)/0.1 = 9
    # One large low-error group cannot drown out smaller high-error groups under group averaging
    s_unbal = np.concatenate([np.zeros(100), np.arange(1.0, 11.0)])
    g_unbal = np.concatenate([np.zeros(100, int), np.arange(1, 11)])
    assert probe.dwr_quantile(s_unbal, g_unbal, 0.1) == pytest.approx(10.0)
    assert conformal_q(s_unbal, 0.1) == pytest.approx(1.0)
    # For multi-case groups (K=12, n_g=20), dwr_quantile uses continuous level 13*0.9/12=0.975 < max (dwr_gmax)
    s_multi = np.arange(1.0, 241.0)
    g_multi = np.repeat(np.arange(12), 20)
    assert probe.dwr_quantile(s_multi, g_multi, 0.1) < probe.group_max_quantile(s_multi, g_multi, 0.1)


def test_group_max_quantile_takes_per_group_max_then_conformal_q():
    s = np.array([0.1, 0.9, 0.2, 1.5, 0.3, 2.0, 0.4, 2.5, 0.5, 3.0])
    g = np.repeat(np.arange(5), 2)
    assert probe.group_max_quantile(s, g, 0.2) == pytest.approx(3.0)
    assert math.isinf(probe.group_max_quantile(s, g, 0.1))


def test_activity_conformal_separates_low_and_high_error_regimes():
    rng = np.random.default_rng(0)
    g = np.repeat(np.arange(12), 10)
    feat = np.concatenate([np.zeros(40), np.ones(40), np.full(40, 2.0)]) + rng.normal(0, 0.01, 120)
    s = np.concatenate([np.full(40, 5.0), np.full(40, 1.0), np.full(40, 0.2)])
    edges, qs, methods = probe.fit_activity_conformal(s, g, feat, 0.1, n_bins=3)
    pred = probe.predict_activity_q(np.array([0.0, 1.0, 2.0]), edges, qs)
    assert pred[0] > pred[1] > pred[2]
    assert methods == ["pooled_in_bin"] * 3                           # 4 groups per bin < 9: DWR is infinite


def test_activity_conformal_reports_dwr_when_a_bin_has_enough_groups():
    g = np.arange(60)                                                  # singleton groups: 20 per bin >= 9
    feat = np.repeat([0.0, 1.0, 2.0], 20)
    _, _, methods = probe.fit_activity_conformal(np.linspace(0, 1, 60), g, feat, 0.1, n_bins=3)
    assert methods == ["dwr"] * 3


def test_matched_violation_throughput_refuses_nan_or_mismatched_inputs():
    with pytest.raises(ValueError):
        probe.matched_violation_throughput(np.array([70.0, 75.0]), np.array([70.0, np.nan]), 72.0, 0.05)
    with pytest.raises(ValueError):
        probe.matched_violation_throughput(np.array([70.0, 75.0]), np.array([70.0]), 72.0, 0.05)


def test_unthrottled_at_applies_a_chosen_margin_to_new_cases():
    t_lim = 72.0
    assert probe.unthrottled_at(np.array([70.0, 71.5, 73.0]), t_lim, None).all()
    assert probe.unthrottled_at(np.array([70.0, 71.5, 73.0]), t_lim, 1.0).tolist() == [True, False, False]
    assert probe.unthrottled_at(np.array([70.0, 71.5, 73.0]), t_lim, -2.0).tolist() == [True, True, True]


def test_group_splits_are_disjoint_and_partition_all_cases():
    g = np.repeat([f"p{i}" for i in range(16)], 5)
    splits = probe.group_splits(g, n_folds=4, seed=0)
    assert len(splits) == 4
    covered = np.zeros(len(g), int)
    for fi, ev in splits:
        assert not (set(g[fi]) & set(g[ev]))
        assert (fi ^ ev).all()
        covered += ev.astype(int)
    assert (covered == 1).all()


def test_matched_violation_throughput_allows_negative_margin_and_ranks_cleaner_predictor():
    t_true = np.array([50.0, 55.0, 62.0, 65.0, 70.0, 75.0, 80.0, 85.0, 90.0, 95.0])
    t_lim = 72.0                                                      # 5 exceedances: 75..95
    # Exact predictor E needs margin ~ 0 (or slightly negative); noisy/biased predictor R loses throughput at same viol
    e_pred = t_true + 1.0                                             # +1 K conservative bias -> negative optimal margin
    r_pred = np.array([68.0, 71.0, 73.0, 74.0, 75.0, 70.0, 76.0, 77.0, 78.0, 79.0])
    e_res = probe.matched_violation_throughput(t_true, e_pred, t_lim, 0.0)
    r_res = probe.matched_violation_throughput(t_true, r_pred, t_lim, 0.0)
    assert e_res["realised_viol"] == 0.0 and r_res["realised_viol"] == 0.0
    assert e_res["margin_K"] < 0.0
    assert e_res["throughput"] > r_res["throughput"]
