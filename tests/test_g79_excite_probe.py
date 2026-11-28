import numpy as np
import pytest

from gates.g79.dry import direct_probe, excite_probe

DT = 5e-4
POLES = (DT, 0.003, 0.012, 0.043)


def test_dc_gain_equals_the_plants_steady_gain():
    rng = np.random.default_rng(0)
    u = rng.normal(size=(400, 3))
    plant = direct_probe.fit_plant([(u, rng.normal(size=(400, 4)))], POLES, DT)
    assert np.allclose(excite_probe.dc_gain(plant.C, 3), plant.steady_gain(), rtol=1e-10, atol=1e-12)


def _bins(rng, n_bins=12, m=3):
    return rng.uniform(0.002, 0.006, n_bins), rng.normal(scale=0.05, size=(n_bins, m))


def test_stimulus_keeps_every_bin_nonnegative_and_holds_levels_for_a_dwell():
    rng = np.random.default_rng(1)
    p_bot, d_bot = _bins(rng)
    # Each direction alone is feasible at +-amp (as for the deck's q), but some combinations are not.
    amp = 0.9 * np.min(p_bot[:, None] / np.abs(d_bot), axis=0)
    worst = p_bot - np.abs(d_bot) @ amp
    assert worst.min() < 0
    u = excite_probe.dwell_stimulus(p_bot, d_bot, amp, 2000, (40, 80), seed=3)
    assert u.shape == (2000, 3)
    assert np.all(p_bot + u @ d_bot.T >= 0)
    for j in range(3):
        assert set(np.unique(u[:, j])) <= {-amp[j], 0.0, amp[j]}
        assert len(set(np.unique(u[:, j]))) >= 2  # the direction is actually excited
        changes = np.flatnonzero(np.diff(u[:, j])) + 1
        runs = np.diff(np.concatenate([[0], changes, [len(u)]]))
        assert runs[:-1].min() >= 40  # a level is never held shorter than the minimum dwell (last run is cut)
    again = excite_probe.dwell_stimulus(p_bot, d_bot, amp, 2000, (40, 80), seed=3)
    assert np.array_equal(u, again)
    assert not np.array_equal(u, excite_probe.dwell_stimulus(p_bot, d_bot, amp, 2000, (40, 80), seed=4))


def test_planted_recovery_is_exact_without_noise_and_exposes_weak_excitation():
    rng = np.random.default_rng(2)
    m = 2
    C = rng.normal(size=(3, len(POLES) * m))
    # Real-like inputs: direction 1 barely moves and only fast, so its gain is poorly determined under noise.
    weak = [np.column_stack([np.repeat(rng.normal(size=8), 60), 1e-3 * rng.normal(size=480)]) for _ in range(3)]
    stim = [excite_probe.dwell_stimulus(np.full(4, 1.0), np.zeros((4, m)), np.array([0.5, 0.5]), 1200, (150, 300), s)
            for s in (5, 6)]
    exact = excite_probe.planted_recovery(weak + stim, (POLES, C), POLES, DT, [], draws=1, seed=0, noise_K=0.0)
    assert max(exact) < 1e-3
    weak_only = excite_probe.planted_recovery(weak, (POLES, C), POLES, DT, [], draws=3, seed=0, noise_K=0.1)
    with_stim = excite_probe.planted_recovery(weak, (POLES, C), POLES, DT, stim, draws=3, seed=0, noise_K=0.1)
    assert weak_only[1] > 0.5 and with_stim[1] < 0.1


def test_slow_vif_flags_a_collinear_slow_mode():
    rng = np.random.default_rng(3)
    fast = [rng.normal(size=(500, 2))]  # white inputs: modes are distinct
    slow_like = [np.cumsum(rng.normal(size=(500, 2)), axis=0) * 1e-3]  # random walk: all modes nearly equal
    assert max(excite_probe.slow_vif(fast, POLES, DT)) < max(excite_probe.slow_vif(slow_like, POLES, DT))


def test_main_refuses_to_overwrite(tmp_path):
    out = tmp_path / "record.json"
    out.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError):
        excite_probe.main(out)
