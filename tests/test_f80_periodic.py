"""F80's periodic proof (gates/f80/dry/periodic.py) on one node with exponential leakage, where steady limits are analytic."""
import json

import numpy as np
import scipy.sparse as sp

from gates.f80 import evaluate as ev
from gates.f80.dry import periodic as pd
from opentsense.power.leaklib import TEMPS
from opentsense.thermal import electrothermal as et, runaway

G, DYN, A_K, AMB = 0.1, 1.0, 0.02, 358.15     # W/K, W, 1/K, K: leakage c exp(a (T - 273.15)), exact past the table


def stepper(period=0.05, steps=10, c_scale=0.275):
    leak = et.LeakModel(TEMPS, c_scale * np.exp(A_K * np.asarray(TEMPS, float))[None], np.array([0]), 1)
    return pd.Stepper(sp.csc_matrix([[G]]), np.array([0.01]), sp.csr_matrix([[1.0]]), np.array([DYN]), leak.tiles,
                      AMB, period, steps), 0.275


def steady(dyn, c):
    return runaway.critical_scale_1tile(1 / G, dyn, c, A_K, AMB) / c  # the helper gives the critical coefficient


def test_constant_power_brackets_the_analytic_steady_limit():
    st, c = stepper()
    s_star = steady(DYN, c)
    safe, bad, seen = pd.bracket(st, 1.0, 0.05, 0.5 * s_star, 1.1 * s_star)
    assert 0.98 * s_star <= safe <= s_star and (bad is None or bad >= s_star)


def test_on_off_power_sits_between_the_peak_and_average_steady_limits():
    st, c = stepper()
    safe, bad, _ = pd.bracket(st, 0.25, 0.05, 0.5 * steady(DYN / 0.25, c), 1.1 * steady(DYN, c))
    assert steady(DYN / 0.25, c) <= safe < steady(DYN, c) and bad > safe


def test_a_scale_above_the_steady_limit_runs_away_from_ambient():
    st, c = stepper()
    assert pd.probe(st, 1.2 * steady(DYN, c), 1.0, np.zeros(1), 0.05)[0] == "runaway"


def stub(safe=1.0, bad=1.05, safe80=1.02):
    rows = [{"window": w, "period_s": p, "steps": k, "duty": d, "periodic_safe": safe80 if k == 80 else safe,
             "periodic_runaway": bad, "steady_peak": [0.5, 0.5], "steady_average": [2.0, 2.0]}
            for w in ev.WINDOWS for p in ev.PERIODS for k in ev.STEPS for d in ev.DUTIES]
    return {"rows": rows, "pins_unchanged": True}


def test_evaluate_passes_fails_and_refuses(tmp_path):
    assert ev.verdict(stub())["verdict"] == "PASS"
    assert ev.verdict(stub(bad=1.5))["bar1_pass"] is False
    assert ev.verdict(stub(safe80=1.06))["bar2_pass"] is False
    assert ev.verdict(stub(bad=None))["verdict"] == "INVALID"
    assert ev.verdict(stub(safe=2.5, safe80=2.5))["verdict"] == "INVALID"
    doc = stub()
    doc["rows"].pop()
    assert ev.verdict(doc)["verdict"] == "INVALID"
    run, out = tmp_path / "run.json", tmp_path / "result.json"
    run.write_text(json.dumps(stub()), encoding="utf-8")
    ev.main(str(run), str(out))
    assert '"verdict": "PASS"' in out.read_text(encoding="utf-8")
