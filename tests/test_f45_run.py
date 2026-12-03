import json
from pathlib import Path

import numpy as np
import pytest

from gates.f45 import calibrate, run
from gates.f45.dry import blend

DRY = Path(__file__).resolve().parents[1] / "gates/f45/dry/blend-v6b.json"


def test_registered_arm_is_the_dry_arm():
    rng = np.random.default_rng(0)
    for lr, lh in [(np.log(13.333333333333334), 0.0), (np.log(7.5), np.log(1.15)), (np.log(0.3), np.log(0.7))]:
        assert calibrate.weights(lr, lh) == blend.weights(lr, lh)
    y = {w: rng.normal(size=16) for w in calibrate.worlds.GRID}
    t = rng.normal(size=16)
    assert calibrate.theta(y, t) == blend.theta(y, t)


def test_weights_sum_to_one_and_hit_nodes():
    assert calibrate.weights(np.log(13.333333333333334), 0.0) == {"r13_h1": 1.0}
    assert abs(sum(calibrate.weights(np.log(2.0), np.log(0.9)).values()) - 1) < 1e-12
    assert calibrate.weights(-5.0, -5.0) == {"r0p3_h0.7": 1.0} and calibrate.weights(9.0, 9.0) == {"r13_h1.4": 1.0}


@pytest.mark.skipif(not DRY.exists(), reason="dry record not present")
def test_floor_is_the_dry_max_over_dev_worlds():
    d = json.loads(DRY.read_text(encoding="utf-8"))
    dev = [w for w in d if w.startswith("dev_")]
    assert run.FLOOR["pow_rel"] == max(d[w]["contrasts"]["pow_rel:blend_cal-recentred"]["sd"] for w in dev)
    assert run.FLOOR["peak_err_K"] == max(d[w]["contrasts"]["peak_err_K:blend_cal-uncalibrated"]["sd"] for w in dev)


def _world(primary, control):
    return {"primary": {"class": run.classify({"diff": primary[0], "ci95": primary[1]}, 0.004)},
            "control": {"class": run.classify({"diff": control[0], "ci95": control[1]}, 0.004)}}


def test_verdict_rules():
    good, null, ctrl = (-0.05, [-0.07, -0.03]), (0.001, [-0.005, 0.006]), (0.1, [0.05, 0.2])
    res = {w: _world(good, ctrl) for w in run.PARAMETRIC} | {run.ICE: _world(null, ctrl)}
    assert run.verdict(res) == "PASS"
    res[run.ICE] = _world((0.02, [0.013, 0.03]), ctrl)                  # ICE worse by > 3x floor
    assert run.verdict(res) == "FAIL"
    res[run.ICE] = _world(null, (0.005, [-0.01, 0.02]))                  # a control that does not fail
    assert run.verdict(res) == "INCONCLUSIVE"
    res[run.ICE] = _world(null, ctrl)
    res[run.PARAMETRIC[0]] = _world((-0.008, [-0.02, 0.004]), ctrl)      # a tie on one parametric world
    assert run.verdict(res) == "FAIL"
