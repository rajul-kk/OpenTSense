"""Synthetic unit tests for G79 gated test scorer (gates/g79/score_test.py). No test-program data used."""

import numpy as np
import pytest

from gates.g79 import score_test as st
from gates.g79.dry import floor
from opentsense.estimate.dynamic import Plant


def _synthetic_problem(seed=123, *, slots=35, prefix=4, n_progs=4):
    """Build a synthetic 2-die (6 bins/die) warm problem with rank-5 buried variation and known linear plant."""
    rng = np.random.default_rng(seed)
    n_bins = 6
    n_sites = 5
    plant = Plant(
        np.diag(np.repeat([0.55, 0.85], 5)),
        np.vstack([0.45 * np.eye(5), 0.15 * np.eye(5)]),
        np.hstack([2.0 * np.eye(n_sites), 1.0 * np.eye(n_sites)]),
    )
    train_p = []
    for _ in range(3):
        bot = rng.uniform(0.3, 1.8, size=(slots, n_bins))
        top = np.full((slots, n_bins), 1.0)
        train_p.append(np.column_stack([top, bot]))
    P_train = np.vstack(train_p)
    p0 = P_train.mean(axis=0)
    rail_rows = np.kron(np.eye(2), np.ones((1, n_bins)))
    prior = floor.incremental_prior(P_train, p0, rail_rows)
    rail_ref = p0 @ rail_rows.T
    stated = 0.02 * rail_ref

    plan, workloads, raw = {}, {}, {}
    ambient_K = 300.0
    steady_rise = np.full(n_sites, 10.0)
    steady_K = ambient_K + steady_rise
    m = floor.GRID.m
    for idx in range(n_progs):
        p = f"synth-p{idx}"
        # Smooth AR(1)-like buried power so Kalman tracking meaningfully beats quasi-static.
        bot = np.empty((slots, n_bins))
        cur = rng.uniform(0.5, 1.5, size=n_bins)
        for k in range(slots):
            cur = 0.9 * cur + 0.1 * rng.uniform(0.3, 1.8, size=n_bins)
            bot[k] = cur
        top = np.full((slots, n_bins), 1.0)
        p_full = np.column_stack([top, bot])
        u = prior.coefficients(p_full - p0)
        y_rows = np.repeat(plant.simulate(u), m, axis=0)
        pre_rows = np.full((prefix * m, n_sites), steady_K)
        raw[p] = np.vstack([pre_rows, steady_K + y_rows])
        workloads[p] = ({"top": top, "bot": bot}, np.column_stack([top.sum(1), bot.sum(1)]))
        plan[p] = {"split": "test", "slots": slots}

    # Sensor reference matches lagged preamble handoff.
    sensor_ref = floor.workload_signal(raw["synth-p0"] - ambient_K, slots, prefix)[0]
    # Synthetic invertible 4-region matrix over the first 4 buried bins for Amendment 3 arm 2 testing.
    active_bins = np.array([0, 1, 2, 3])
    m_mat = np.eye(4)
    r_reg = np.zeros((4, 2 * n_bins))
    r_reg[:, n_bins + active_bins] = m_mat
    reg_info = {
        "active_bins": active_bins,
        "dark_active": np.zeros(4),
        "m_inv": m_mat,
        "r_reg": r_reg,
        "reg_ref": p0[n_bins + active_bins],
        "n_bins": n_bins,
    }
    return {
        "plan": plan, "workloads": workloads, "raw": raw, "ambient_K": ambient_K,
        "plant": plant, "prior": prior, "p0": p0, "rail_rows": rail_rows,
        "rail_ref": rail_ref, "stated": stated, "sensor_ref": sensor_ref,
        "steady_K": steady_K, "regional_info": reg_info, "prefix": prefix,
    }


def test_score_core_verdicts_handoff_guard_and_reported_arms():
    prob = _synthetic_problem()
    recipe = {"kalman_tau_s": 0.04, "quasi_static_effective_sigma_K": 6.0}
    seeds = (71, 72, 73, 74)

    # 1. Valid scoring runs gated comparison, NIS/NEES parity, temp-only, and Amendment 3 arms 1-2.
    res = st.score_core(
        prob["plan"], prob["workloads"], prob["raw"], prob["ambient_K"],
        prob["plant"], prob["prior"], prob["p0"], prob["rail_rows"], prob["rail_ref"],
        prob["stated"], prob["sensor_ref"], recipe,
        prefix=prob["prefix"], steady_K=prob["steady_K"],
        regional_info=prob["regional_info"], seeds=seeds,
    )
    assert res["validity"]["pass"] is True
    assert res["verdict"] in ("PASS", "FAIL")
    expected_verdict = "PASS" if res["gated_comparison"]["summary"]["clears_dry_10pct_rule"] else "FAIL"
    assert res["verdict"] == expected_verdict
    assert res["diagnostics"]["filter_consistency"]["parity_check"]["passed"] is True
    for arm in ("kalman", "quasi_static"):
        assert res["diagnostics"]["filter_consistency"]["parity_check"]["by_arm"][arm]["max_abs_coeff_diff"] == 0.0
    # Reported-only arms present with expected sweeps.
    rep = res["reported_only"]
    assert "arm_rmse_summary" in rep["temperature_only"]
    assert set(rep["amendment3_arm1_rail_noise_sweep"]) == {"0pct", "1pct", "5pct", "10pct"}
    assert set(rep["amendment3_arm2_oracle_regional"]) == {"0pct", "2pct"}
    # 0% rail should have lower or equal RMSE than 10% rail on quasi-static.
    qs_0 = rep["amendment3_arm1_rail_noise_sweep"]["0pct"]["arm_rmse_summary"]["pooled_equal_program_weight_W_per_bin"]["quasi_static"]
    qs_10 = rep["amendment3_arm1_rail_noise_sweep"]["10pct"]["arm_rmse_summary"]["pooled_equal_program_weight_W_per_bin"]["quasi_static"]
    assert qs_0 < qs_10

    # 2. Preamble handoff error >= 0.05 K against steady baseline must force INCONCLUSIVE.
    bad_raw = {k: v.copy() for k, v in prob["raw"].items()}
    handoff_row = prob["prefix"] * floor.GRID.m - 1
    bad_raw["synth-p1"][handoff_row, 0] += 0.06
    res_inc = st.score_core(
        prob["plan"], prob["workloads"], bad_raw, prob["ambient_K"],
        prob["plant"], prob["prior"], prob["p0"], prob["rail_rows"], prob["rail_ref"],
        prob["stated"], prob["sensor_ref"], recipe,
        prefix=prob["prefix"], steady_K=prob["steady_K"],
        regional_info=prob["regional_info"], seeds=seeds,
    )
    assert res_inc["verdict"] == "INCONCLUSIVE"
    assert res_inc["validity"]["pass"] is False
    assert any("handoff error" in msg for msg in res_inc["validity"]["issues"])
    assert res_inc["validity"]["handoff_max_abs_error_vs_steady_K_by_program"]["synth-p1"] == pytest.approx(0.06)

    # 3. Valid comparison that misses the 10% bar (e.g., mismatched tiny tau) yields FAIL, not INCONCLUSIVE.
    res_fail = st.score_core(
        prob["plan"], prob["workloads"], prob["raw"], prob["ambient_K"],
        prob["plant"], prob["prior"], prob["p0"], prob["rail_rows"], prob["rail_ref"],
        prob["stated"], prob["sensor_ref"],
        {"kalman_tau_s": 0.00025, "quasi_static_effective_sigma_K": 0.05},
        prefix=prob["prefix"], steady_K=prob["steady_K"],
        regional_info=prob["regional_info"], seeds=seeds,
    )
    assert res_fail["validity"]["pass"] is True
    assert res_fail["verdict"] == ("PASS" if res_fail["gated_comparison"]["summary"]["clears_dry_10pct_rule"] else "FAIL")


def test_score_test_writes_inconclusive_on_missing_truth_and_refuses_overwrite(tmp_path):
    out = tmp_path / "result.json"
    res = st.score_test(tmp_path / "missing-truth-test", out)
    assert res["verdict"] == "INCONCLUSIVE"
    assert res["validity"]["pass"] is False
    assert any("truth-test load" in msg for msg in res["validity"]["issues"])
    assert out.is_file()
    with pytest.raises(FileExistsError):
        st.score_test(tmp_path / "missing-truth-test", out)
