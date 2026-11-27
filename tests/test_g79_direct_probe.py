from types import SimpleNamespace

import numpy as np

from gates.g79.dry import direct_probe

DT = 5e-4
POLES = (DT, 0.003, 0.012, 0.043)


def test_fit_recovers_a_modal_system_and_its_gain():
    rng = np.random.default_rng(0)
    truth = direct_probe.fit_plant([(np.eye(2), np.eye(2))], POLES, DT)  # shape template only
    C = rng.normal(size=(3, len(truth.A)))
    true = type(truth)(A=truth.A, B=truth.B, C=C)
    traces = [(u, true.simulate(u)) for u in (rng.normal(size=(600, 2)) for _ in range(3))]
    fitted = direct_probe.fit_plant(traces, POLES, DT, ridge=1e-12)
    assert direct_probe.prediction_rmse(fitted, traces) < 1e-6
    assert np.allclose(fitted.steady_gain(), true.steady_gain(), rtol=1e-4, atol=1e-6)


def test_states_match_the_plant_recursion():
    u = np.random.default_rng(1).normal(size=(50, 2))
    states, _ = direct_probe.mode_states(u, POLES, DT)
    plant = direct_probe.fit_plant([(u, u)], POLES, DT)
    x, rows = np.zeros(len(plant.A)), []
    for row in u:
        x = plant.A @ x + plant.B @ row
        rows.append(x.copy())
    assert np.allclose(states, np.array(rows))


def test_preamble_decay_estimate_reads_slot_end_rows_only(monkeypatch):
    tau, m, prefix = 0.043, 2, 620
    grid = SimpleNamespace(dt=DT, m=m)
    rows = np.arange(prefix * m)
    t = (rows + 1) * DT / m
    rise = 5 * (1 - np.exp(-t / tau))
    # Rows that do not end a slot carry noise, so reading a neighbouring row gives a wrong decay.
    off_end = (rows + 1) % m != 0
    rise[off_end] += np.random.default_rng(2).uniform(-1, 1, off_end.sum())
    monkeypatch.setattr(direct_probe.floor, "slot_truth", lambda raw, grid: raw)  # no sensor lag
    median, (lo, hi) = direct_probe.preamble_tau_s({"p": rise[:, None] * np.ones((1, 3))}, ["p"], 0.0, prefix, grid)
    assert abs(median - tau) < 1e-9 and abs(lo - tau) < 1e-9 and abs(hi - tau) < 1e-9


def test_probe_reports_the_analytic_tail_and_gain_of_two_modes():
    # Two modes with unequal weights, so a one-slot shift of the impulse changes both ratios.
    taus, weights = (0.002, 0.04), np.array([[3.0, 1.0]])
    a = np.exp(-DT / np.array(taus))
    u = np.random.default_rng(3).normal(size=(600, 1))
    shape = direct_probe.fit_plant([(u, u)], taus, DT)
    true = type(shape)(A=shape.A, B=shape.B, C=weights)
    traces = {name: (x, true.simulate(x)) for name, x in (("a", u), ("b", u[::-1].copy()))}
    prepared = SimpleNamespace(training=traces, cal=["a"], coeffs={"a": u}, clean={"a": traces["a"][1]})
    out = direct_probe.probe(prepared, taus, DT)

    def impulse(n):
        return (weights[0] * (1 - a) * a ** np.arange(n)[:, None]).sum(axis=1)

    h = impulse(192)
    assert np.isclose(out["impulse_last_10_of_192_norm_fraction"], np.linalg.norm(h[182:]) / np.linalg.norm(h), rtol=1e-3)
    short, long = impulse(direct_probe.SHORT).sum(), impulse(direct_probe.LONG).sum()
    gain = out[f"reconstructed_gain_change_{direct_probe.SHORT}_to_{direct_probe.LONG}"]
    assert np.isclose(gain, abs(long - short) / abs(short), rtol=1e-3)
    assert out["train_rmse_K"] < 1e-4  # ridge bias only


def test_rule_poles_follow_the_measured_mode():
    assert direct_probe.rule_poles(0.04, DT) == (DT, 0.0025, 0.01, 0.04)
