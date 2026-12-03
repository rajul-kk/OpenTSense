"""F44 (G85) sealed runner: bars and verdict on synthetic test units (no case sets, no test split)."""
import json

import numpy as np

from gates.f44 import run
from gates.f44.capture_bond import TIERS

GROUPS = np.repeat(np.arange(4), 5)                  # 4 test programs x 5 cases, like g71's test split
FLOORS = {f"{a}-{b}/{n}": 0.001 for a, b in [(run.TOP, run.BASE), *run.THIN.items()] for n in run.PRIMARY}
ORDER = sorted(run.THICK, key=lambda t: -TIERS[t][0])   # r13 ... r0p3


def unit(pow_rel, peak=0.2):
    """Synthetic test unit: buried pow_rel (scalar, or one value per program) and peak error for every estimator."""
    m = {k: np.zeros((len(GROUPS), 2)) for k in run.FIELDS}
    m["pow_rel"][:, 1] = np.asarray(pow_rel, dtype=float)[GROUPS] if np.ndim(pow_rel) else pow_rel
    m["peak_err_K"][:, 1] = peak
    return {e: {k: v.copy() for k, v in m.items()} for e in run.NAMES}


def units(rise=0.02, top=None, base_peak=0.2, series=None):
    """Buried pow_rel rising as R'' falls (or `series` over ORDER); thin twins equal their thick tier; `top`
    overrides r0p3's pow_rel."""
    vals = series or [0.12 + rise * j for j in range(len(ORDER))]
    u = {t: unit(v) for t, v in zip(ORDER, vals)}
    if top is not None:
        u["r0p3"] = unit(top)
    u[run.BASE] = unit(vals[0], peak=base_peak)
    u.update({thin: u[thick] for thick, thin in run.THIN.items()})
    return u


NOBUR = unit(0.12, peak=0.5)


def test_rising_power_error_with_a_working_control_passes():
    res = run.evaluate(units(), NOBUR, GROUPS, 1, FLOORS)
    assert res["bars"] == {"primary": True, "trend": True, "control2": True}
    assert run.verdict(res, True) == "PASS"
    assert not any(c["confound"] for c in res["thin"].values())


def test_flat_power_error_fails_and_constant_trend_cannot_hold():
    res = run.evaluate(units(rise=0.0), NOBUR, GROUPS, 1, FLOORS)
    assert not res["bars"]["primary"] and not res["bars"]["trend"]
    assert run.verdict(res, True) == "FAIL"
    json.dumps(run.json_safe(res), allow_nan=False)  # the NaN trend is written as null, not as a bare NaN


def test_primary_needs_the_ci_above_zero_even_when_the_mean_clears_three_floors():
    res = run.evaluate(units(top=[0.42, 0.42, 0.42, -0.38]), NOBUR, GROUPS, 1, FLOORS)
    p = res["primary"]["ridge_map"]
    assert p["diff"] >= p["threshold"] and p["ci95"][0] <= 0
    assert not res["bars"]["primary"] and run.verdict(res, True) == "FAIL"


def test_primary_needs_three_floors_even_when_the_ci_is_above_zero():
    res = run.evaluate(units(top=0.12 + 0.002), NOBUR, GROUPS, 1, FLOORS)
    p = res["primary"]["ridge_map"]
    assert p["ci95"][0] > 0 and p["diff"] < p["threshold"]
    assert not res["bars"]["primary"]


def test_primary_needs_both_estimators():
    u = units()
    u["r0p3"] = {e: {k: v.copy() for k, v in m.items()} for e, m in u["r0p3"].items()}
    u["r0p3"]["bayes_ref"]["pow_rel"][:, 1] = 0.12            # bayes_ref flat, ridge_map still rises
    res = run.evaluate(u, NOBUR, GROUPS, 1, FLOORS)
    assert res["primary"]["ridge_map"]["holds"] and not res["primary"]["bayes_ref"]["holds"]
    assert not res["bars"]["primary"] and run.verdict(res, True) == "FAIL"


def test_trend_can_fail_while_the_primary_contrast_holds():
    res = run.evaluate(units(series=[0.12, 0.21, 0.20, 0.19, 0.13, 0.22]), NOBUR, GROUPS, 1, FLOORS)
    assert res["bars"]["primary"] and not res["bars"]["trend"]
    assert run.verdict(res, True) == "FAIL"


def test_control_that_cannot_fail_makes_the_run_inconclusive():
    res = run.evaluate(units(), unit(0.12, peak=0.2), GROUPS, 1, FLOORS)   # nobur8 peak under 0.30 K
    assert not res["bars"]["control2"]
    assert run.verdict(res, True) == "INCONCLUSIVE"


def test_control_needs_the_layout_with_buried_sensors_under_its_bar():
    res = run.evaluate(units(base_peak=0.3), NOBUR, GROUPS, 1, FLOORS)   # r13 not under 0.25 K
    assert not res["bars"]["control2"] and run.verdict(res, True) == "INCONCLUSIVE"


def test_incomplete_is_inconclusive():
    assert run.verdict(run.evaluate(units(), NOBUR, GROUPS, 1, FLOORS), False) == "INCONCLUSIVE"


def test_non_finite_power_peak_or_floor_is_inconclusive():
    u = units()
    u["r0p3"] = unit(float("nan"))
    cases = [(u, NOBUR, FLOORS), (units(base_peak=float("nan")), NOBUR, FLOORS),
             (units(), unit(0.12, peak=float("nan")), FLOORS),
             (units(), NOBUR, {**FLOORS, f"{run.TOP}-{run.BASE}/ridge_map": float("nan")})]
    for uu, nb, fl in cases:
        res = run.evaluate(uu, nb, GROUPS, 1, fl)
        assert not res["finite"] and run.verdict(res, True) == "INCONCLUSIVE"


def test_thin_twin_that_differs_beyond_three_floors_is_flagged_without_changing_the_verdict():
    u = units()
    u["r0p3_thin"] = unit(0.12 + 0.02 * 5 - 0.01)
    res = run.evaluate(u, NOBUR, GROUPS, 1, FLOORS)
    assert res["thin"]["r0p3-r0p3_thin/ridge_map"]["confound"]
    assert not res["thin"]["r1p2-r1p2_thin/ridge_map"]["confound"]
    assert run.verdict(res, True) == "PASS"


def test_floors_keep_the_primary_and_the_r0p3_thin_pair_apart():
    key = lambda n: f"{n}/{run.DIE}/pow_rel"
    tiers = {run.TOP: {"vs_base": {key(n): {"floor_sd": 0.1} for n in run.PRIMARY}}}
    pairs = {f"{t}-{tn}": {key(n): {"floor_sd": 0.2} for n in run.PRIMARY} for t, tn in run.THIN.items()}
    f = run.floors_from(tiers, pairs)
    assert len(f) == 3 * len(run.PRIMARY)
    assert f["r0p3-r13/ridge_map"] == 0.1 and f["r0p3-r0p3_thin/ridge_map"] == 0.2


def test_reported_scores_cover_every_estimator_but_field_model_power():
    s = run.reported_scores({"r13": unit(0.12, peak=0.3)}, GROUPS, ["top", "bot"])["r13"]
    assert len(s) == 2 * (2 * len(run.NAMES) - 1) and "field_model/bot/pow_rel" not in s
    assert s["ridge_map/bot/peak_err_K"] == 0.3 and s["bayes_ref/bot/pow_rel"] == 0.12


def test_trend_needs_both_estimators():
    u = {t: {e: {k: v.copy() for k, v in m.items()} for e, m in x.items()} for t, x in units().items()}
    for t, v in zip(ORDER, [0.12, 0.21, 0.20, 0.19, 0.13, 0.22]):   # bayes_ref only: no rank trend
        u[t]["bayes_ref"]["pow_rel"][:, 1] = v
    res = run.evaluate(u, NOBUR, GROUPS, 1, FLOORS)
    assert res["trend_spearman_vs_R"]["ridge_map"] <= run.TREND_MAX < res["trend_spearman_vs_R"]["bayes_ref"]
    assert res["bars"]["primary"] and not res["bars"]["trend"]
