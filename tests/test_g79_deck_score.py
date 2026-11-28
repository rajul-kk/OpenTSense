import numpy as np
import pytest

from gates.g79.dry import deck_score as ds
from opentsense.estimate.dynamic import Plant

POLES_S = (0.0005, 0.003, 0.012, 0.043)
DIRS = (0, 4)
Q = np.array([-0.3, 0.65])  # large enough that the weak direction's plateau clears the 0.1 K signal check


def modal_plant(weights, poles=POLES_S, n_dirs=5, sites=3, seed=0, direction_gain=(1, 1, 1, 1, 0.1)):
    """Per-direction mode banks with readout weights[mode] scaled per site (weights sum to the mode gain).
    Direction 4 is ten times weaker per unit input, like the deck's weakest column."""
    a = np.exp(-ds.GRID.dt / np.asarray(poles))
    rng = np.random.default_rng(seed)
    site_scale = rng.uniform(2.0, 4.0, size=(sites, n_dirs)) * np.asarray(direction_gain)
    C = np.hstack([w * site_scale for w in weights])
    return Plant(A=np.diag(np.repeat(a, n_dirs)), B=np.vstack([(1 - ai) * np.eye(n_dirs) for ai in a]), C=C)


def measured(plant, q=Q, dirs=DIRS):
    return plant.markov(ds.STEP_SLOTS).cumsum(axis=0)[:, :, list(dirs)] * q


FULL = modal_plant((0.2, 0.2, 0.2, 0.4))
REDUCED = modal_plant((0.2, 0.2, 0.2), poles=POLES_S[:3])


def test_consistent_system_passes_and_reduced_control_fails():
    scored = ds.score(measured(FULL), Q, DIRS, FULL, REDUCED)
    assert scored["measured_valid"] and scored["deck_pass"], scored["checks"]
    assert scored["model"]["rmse_final_K"]["pooled"] < 1e-12
    assert scored["control_fails"]
    assert scored["control"]["settled_gain"]["pooled"] > ds.LIMIT_REL


def test_one_direction_gain_error_fails_even_when_pooled_passes():
    R = measured(FULL)
    R[:, :, 1] *= 1.25  # weak direction mis-modelled by 20%; the strong direction dominates the pool
    scored = ds.score(R, Q, DIRS, FULL, REDUCED)
    gains = scored["model"]["settled_gain"]
    assert gains["by_direction"]["4"] > ds.LIMIT_REL
    assert gains["pooled"] <= ds.LIMIT_REL  # the pool alone would hide it
    assert not scored["model"]["settled_gain_pass"] and not scored["deck_pass"]


def test_control_that_matches_the_system_is_not_a_miss():
    scored = ds.score(measured(FULL), Q, DIRS, FULL, FULL)
    assert scored["deck_pass"] and not scored["control_fails"]


def test_a_post_5ms_only_miss_is_not_control_evidence():
    q = Q * 4
    slow_fast = modal_plant((0.0, 0.0, 0.6, 0.4))  # same settled gain, different early decay
    scored = ds.score(measured(FULL, q), q, DIRS, FULL, slow_fast)
    assert scored["control"]["settled_gain_pass"] and scored["control"]["rmse_final_pass"]
    assert not scored["control"]["rmse_post_5ms_pass"]
    assert not scored["control_fails"]


def test_nonfinite_or_unscorable_measurements_are_invalid_not_failed():
    R = measured(FULL)
    R[100, 0, 0] = np.nan
    with pytest.raises(ValueError, match="nonfinite"):
        ds.score(R, Q, DIRS, FULL, REDUCED)
    R = measured(FULL)
    R[:, :, 1] = 0.0  # no measured gain: every measured denominator in direction 4 is zero
    R[0, :, 1] = 1e-9  # keep markov_from_steps' first-row check satisfied
    scored = ds.score(R, Q, DIRS, FULL, REDUCED)
    assert not scored["measured_denominators_ok"] and not scored["measured_valid"]
    assert not scored["control_fails"] and not scored["deck_pass"]


def test_weak_signal_invalidates_the_deck():
    scored = ds.score(measured(FULL, q=Q * 1e-3), Q * 1e-3, DIRS, FULL, REDUCED)
    assert not scored["checks"]["signal"] and not scored["measured_valid"]
    assert not scored["deck_pass"] and not scored["control_fails"]


def test_pilot_scores_a_single_direction():
    scored = ds.score(measured(FULL, Q[1:], (4,)), Q[1:], (4,), FULL, REDUCED)
    assert scored["deck_pass"] and scored["control_fails"]
    verdict = ds.pilot_verdict(scored, {"pass": True}, cost_ok=True)
    assert verdict == {"proceed": True, "reasons": []}
    assert ds.pilot_verdict(scored, {"pass": False}, cost_ok=True)["reasons"] == ["absolute_baseline"]


def test_response_uses_slot_end_rows_and_refuses_a_different_preamble():
    n = (ds.PREAMBLE_SLOTS + ds.STEP_SLOTS) * ds.GRID.m
    ref = np.full((n, 2), 300.0)
    unit = ref.copy()
    unit[ds.PREAMBLE_SLOTS * ds.GRID.m:] += 1.0
    R = ds.response(unit, ref, 300.0)
    assert R.shape == (ds.STEP_SLOTS, 2) and np.all(R > 0) and np.all(np.diff(R[:, 0]) >= 0)
    assert ds.step_rows(0) == (ds.PREAMBLE_SLOTS + 1) * ds.GRID.m - 1
    unit[0, 0] += 1e-9
    with pytest.raises(ValueError, match="preamble"):
        ds.response(unit, ref, 300.0)


@pytest.mark.parametrize(("offset", "ok"), [(0.0499, True), (0.05, False), (0.08, False)])
def test_absolute_check_is_strict_at_the_limit(offset, ok):
    n = (ds.PREAMBLE_SLOTS + ds.STEP_SLOTS) * ds.GRID.m
    steady = np.array([320.0, 321.0])
    ref = np.tile(steady, (n, 1))
    ref[-1, 1] += offset
    result = ds.absolute_check(ref, steady, steady.copy())
    assert result["pass"] is ok
    assert result["after_site"] == (1 if offset else 0)
