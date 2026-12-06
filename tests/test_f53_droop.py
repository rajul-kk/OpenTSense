"""Tests for F53's droop model (gates/f53/run.py)."""
import json
import os

import numpy as np
import pytest

from gates.f53 import run as f53


class _Cases:
    """The few CaseSet fields power_share reads: 2 bins per side on a 4 x 4 grid, one die."""

    def __init__(self, P, split):
        self.a = {"P": np.asarray(P, float)}
        self.T = np.zeros((len(P), 1, 4, 4))
        self.sensors = np.array([[0, 0, 0], [0, 3, 3]])
        self._split = np.asarray(split)

    def idx(self, name):
        return np.flatnonzero(self._split == name)


def test_power_share_is_over_the_train_maximum_not_each_case():
    cs = _Cases([[[1.0, 0, 0, 4.0]], [[0.5, 0, 0, 1.0]], [[8.0, 0, 0, 2.0]]], ["train", "train", "test"])
    p = f53.power_share(cs)
    # sensor (0, 0) sits in bin 0, sensor (3, 3) in bin 3; the train split's largest bin is 4
    assert np.allclose(p, [[0.25, 1.0], [0.125, 0.25], [2.0, 0.5]])


def test_droop_adds_only_inside_and_scales_with_A_eta_and_p():
    static = np.array([[0.5, 0.0], [0.5, 0.0]])
    inside = np.array([True, False])
    p = np.ones((2, 2))
    rng = np.random.default_rng(0)
    out = f53.droop(static, inside, p, 0.1, 0.005, rng)
    assert np.all(out[:, 1] == 0.0)                                # outside the block: static only
    extra = out[:, 0] - 0.5
    assert np.all(extra >= 0) and np.all(extra <= 0.1 * f53.VDD_MV * 2 * 0.005)
    assert np.array_equal(f53.droop(static, inside, p, 0.0, 0.005, rng), static)


def test_droop_seeds_differ_by_arm_and_seed_but_repeat():
    a = f53.droop_rng(31, 0.1, 0.005).random(3)
    assert np.array_equal(a, f53.droop_rng(31, 0.1, 0.005).random(3))
    assert not np.array_equal(a, f53.droop_rng(31, 0.1, 0.005, seed=2).random(3))
    assert not np.array_equal(a, f53.droop_rng(31, 0.2, 0.005).random(3))


DRY = "gates/f53/dry/run_v2/scores.json"


@pytest.mark.skipif(not os.path.exists(DRY), reason="dry output not present")
def test_a_nan_interval_in_any_arm_makes_the_run_invalid(tmp_path):
    from gates.f53 import evaluate as ev
    d = json.load(open(DRY))
    k = next(n for n in d["runs"] if n.startswith(ev.arm(*f53.CANFAIL)))
    d["runs"][k]["vs_average"]["top"]["rmse_K"]["ci95"][1] = float("nan")
    json.dump(d, open(tmp_path / "scores.json", "w"))
    ev.main(str(tmp_path), dry=True)
    r = json.load(open(tmp_path / "result.json"))
    assert r["checks"]["finite"] is False and "gated" not in r and r["canfail_chips_below_average"] is None


def test_a_run_directory_takes_one_attempt(tmp_path):
    (tmp_path / "attempt").write_text("chips 1-5\n")
    with pytest.raises(FileExistsError):
        f53.main(str(tmp_path), 1, 5)
