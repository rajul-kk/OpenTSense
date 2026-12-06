"""Tests for F51's part (a) exploratory proxy (gates/f51/dry/held_out_a.py)."""
import numpy as np
import pytest

from gates.f51.dry import held_out_a as ha


def test_weighted_quantile_sorts_and_gives_each_program_equal_weight():
    v = np.array([10.0, 0.0, 0.0, 0.0, 0.0])        # unsorted; program b: one 10, program a: four zeros
    p = np.array(["b", "a", "a", "a", "a"])
    assert ha.weighted_quantile(v, p, 0.4) == 0.0
    assert ha.weighted_quantile(v, p, 0.6) == 10.0   # unweighted, the 0.6 quantile would be 0
    assert ha.weighted_quantile(v, p, 1.0) == 10.0   # no index past the end


def test_weighted_quantile_exact_boundary_survives_float_drift():
    v = np.tile([0.0] * 9 + [10.0], 15)              # 15 programs, weight share of 0 is exactly 0.9
    assert ha.weighted_quantile(v, np.repeat(np.arange(15), 10), 0.9) == 0.0


def test_rates_are_per_program_and_strictly_above():
    v = np.array([1.0, 2.0, 3.0, 2.0, 2.0, 2.0])
    p = np.array(["a", "a", "a", "b", "b", "b"])
    assert ha.rates(v, p, 2.0) == {"a": pytest.approx(1 / 3), "b": 0.0}


def _case(extra=None):
    """Two programs and idle, 2 cases each, on dies 'top' (flat) and 'base'; peak at cell 0 unless moved."""
    T = np.zeros((6, 2, 1, 3))
    T[:4, 1, 0, 0] = 1.0                              # active cases peak at cell 0; idle stays at 0 W
    for k, cell, val in extra or []:
        T[k, 1, 0, cell] = val
    return {"T": T, "group": np.array(["a", "a", "b", "b", "idle", "idle"]), "dies": ["top", "base"], "cell_um": 100.0}


def test_compare_scores_both_builds_on_the_same_pairs():
    cal = _case([(1, 1, 0.05)])                       # calibration: a sub-noise bump, the peak never moves
    held = _case([(1, 2, 3.0), (3, 2, 3.0)])          # held out: one case per program peaks at cell 2
    r = ha.compare(cal, held, "base", ("within",))
    assert r["threshold_K"] == 0.0
    # each program has 2 within, 4 switch, 4 to_idle and 4 from_idle pairs; held out: 2 within + 2 switch + 2
    # from_idle (each idle case -> the moved case) cool the old site; calibration: no pair cools by more than 0
    assert r["held_out"] == pytest.approx(6 / 14) and r["calibration"] == 0.0
    assert r["excess"] == pytest.approx(6 / 14)
    assert r["per_class"]["within"] == {"held_out": 1.0, "calibration": 0.0}
    assert r["per_class"]["to_idle"]["held_out"] == 0.0
    assert ha.compare(cal, cal, "base", ("within",))["excess"] == 0.0   # no shift, no excess
    assert ha.compare(cal, held, "top", ("within",))["held_out"] == 0.0  # the named die is used


def test_threshold_classes_and_scored_pairs_are_separate():
    """Calibration whose programs peak at different cells: within cooling 0, switch cooling 1 K."""
    cal = _case([(2, 0, 0.0), (2, 2, 1.0), (3, 0, 0.0), (3, 2, 1.0)])
    static = ha.compare(cal, cal, "base", ("within",))
    assert static["threshold_K"] == 0.0
    # no shift, no excess, even though the switch pairs exceed the within threshold on both sides
    assert static["calibration"] == static["held_out"] > 0 and static["excess"] == 0.0
    assert static["excess_ci95"] == [0.0, 0.0]
    assert static["calibration_above_noise"] == static["calibration"]   # the 1 K coolings clear the 0.1 K floor
    full = ha.compare(cal, cal, "base", ha.mv.CLASSES)
    assert full["threshold_K"] == 1.0                                    # thr_classes now include the switch pairs
    assert full["calibration"] == full["calibration_above_noise"] == 0.0  # max(thr, noise) == thr above the floor


def test_excess_is_paired_per_program():
    cal = _case()
    held = _case([(1, 2, 3.0)])                       # only program a moves
    r = ha.compare(cal, held, "base", ("within",))
    assert r["excess"] == pytest.approx(r["held_out"] - r["calibration"])
    assert r["excess_ci95"][0] <= r["excess"] <= r["excess_ci95"][1]
    assert r["excess_ci95"][0] < r["excess_ci95"][1]  # the two programs differ, so the interval has width


def test_noise_floor_filters_sub_noise_cooling():
    cal = _case()
    held = _case([(0, 1, 0.98), (2, 1, 0.98), (1, 1, 1.05), (3, 1, 1.05)])   # near-tied cells: every cooling <= 0.07 K
    r = ha.compare(cal, held, "base", ("within",))
    assert r["held_out"] > 0 and r["held_out_above_noise"] == 0.0
