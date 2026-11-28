import numpy as np
import pytest

from opentsense.power import meter


def _planted(seed=0, n=200, p=300, true=(3, 50, 120)):
    rng = np.random.default_rng(seed)
    X = rng.poisson(20.0, size=(n, p)).astype(float)
    W = np.zeros((p, 4))
    W[list(true)] = rng.uniform(0.5, 2.0, size=(len(true), 4))
    Y = 1.0 + X @ W + rng.normal(0, 0.05, size=(n, 4))
    return X, Y, W


def test_select_shared_recovers_planted_signals_and_refit_is_accurate():
    X, Y, W = _planted()
    sel = meter.select_shared(X, Y, 3)
    assert sorted(sel.tolist()) == [3, 50, 120]
    _b, Wf = meter.fit_linear(X[:, sel], Y)
    assert np.allclose(Wf[np.argsort(sel)], W[[3, 50, 120]], rtol=0.02)


def test_distinct_columns_drops_constant_and_duplicate_columns():
    X = np.array([[1, 5, 1, 2], [2, 5, 2, 3], [3, 5, 3, 1]], dtype=float)
    assert meter.distinct_columns(X).tolist() == [0, 3]


def test_select_shared_refuses_constant_columns():
    X, Y, _ = _planted()
    X[:, 7] = 4.0
    with pytest.raises(ValueError, match="constant"):
        meter.select_shared(X, Y, 3)


def test_quantise_bounds_error_by_half_step_per_output():
    W = np.array([[1.0, -0.2], [0.33, 0.1], [-0.71, 0.05]])
    for bits in (8, 4):
        step = np.abs(W).max(axis=0) / (2 ** (bits - 1) - 1)
        assert np.all(np.abs(meter.quantise(W, bits) - W) <= step / 2 + 1e-12)
    assert np.allclose(meter.quantise(np.zeros((2, 1)), 4), 0)
