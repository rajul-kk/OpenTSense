"""G79 truth checkpoints and estimator controls with independent small traces."""

import json
from dataclasses import replace

import numpy as np
import pytest

from gates.g79.dry import cost, floor, truth
from opentsense import manifest
from opentsense.estimate.dynamic import Plant, PowerPrior, era
from opentsense.stack import model


def test_train_trace_identification_recovers_the_known_lagged_plant():
    result = floor.analytic_check()
    assert result["row_end_max_abs_K"] < 1e-12
    assert result["prediction_max_abs_K"] < 1e-9
    assert result["steady_gain_max_abs_K_per_W"] < 1e-9


def test_input_and_site_order_survive_identification():
    plant = Plant(np.diag([0.6, 0.4]), np.array([[0.1, 0.7], [0.81, 0.23]]), np.eye(2))
    rng = np.random.default_rng(18)
    train = [rng.normal(size=(120, 2)), rng.normal(size=(130, 2))]
    h, report = floor.identify([(u, plant.simulate(u)) for u in train], horizon=48, ridge=0)
    assert report["excitation_rank"] == 96
    fitted = era(h, order=2, rows=8)
    pulse = np.zeros((15, 2))
    pulse[1, 1] = 1
    pulse[4, 0] = 2
    np.testing.assert_allclose(fitted.simulate(pulse), plant.simulate(pulse), atol=1e-9, rtol=0)


class Arm:
    def __init__(self, guess):
        self.guess = guess
        self.prior = PowerPrior(np.eye(2), np.zeros(2), np.eye(2), 0.9)

    def run(self, *observed):
        self.observed = observed
        return self.guess


def test_pair_uses_the_same_arrays_and_rail_noise_is_independent_of_temperature_noise():
    totals = np.tile([7.0, 1.1], (14, 1))
    rows = np.zeros((len(totals) * floor.GRID.m, 2))
    stated = np.array([0.14, 0.02])
    obs = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0])
    noiseless = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0], noisy=False)
    assert np.any(obs[0] != noiseless[0])
    np.testing.assert_array_equal(obs[1], noiseless[1])
    np.testing.assert_array_equal(obs[2], np.broadcast_to(stated, totals.shape))
    assert not np.array_equal(obs[1], floor.observations(rows, totals, stated, "cal-b", floor.FLOOR_SEEDS[0])[1])
    again = floor.observations(rows, totals, stated, "cal-a", floor.FLOOR_SEEDS[0])
    for x, y in zip(obs, again, strict=True):
        np.testing.assert_array_equal(x, y)
    qs, kal = Arm(totals + 1), Arm(totals + 0.5)
    pair = floor.paired_scores(qs, kal, obs, totals, slice(1, None))
    assert all(q is k is o for q, k, o in zip(qs.observed, kal.observed, obs, strict=True))
    assert pair["reduction_pct"] == pytest.approx(50)


def test_degraded_arm_can_fail_the_ten_percent_mean_bar_with_positive_lower_bound():
    def summarize_reduction(kalman):
        return floor.summarize({p: [floor.pair(1, kalman), floor.pair(2, 2 * kalman)]
                                for p in ("cal-a", "cal-b")})

    assert summarize_reduction(0.89)["clears_dry_10pct_rule"]
    assert summarize_reduction(0.90)["clears_dry_10pct_rule"]
    degraded = summarize_reduction(0.91)
    assert degraded["lower_95_pct_program_bootstrap"] > 0
    assert not degraded["clears_dry_10pct_rule"]


def test_per_program_means_take_precedence_over_pooled_rmse():
    summary = floor.summarize({"a": [floor.pair(10, 7), floor.pair(10, 9)],
                               "b": [floor.pair(1, 1), floor.pair(1, 1)]})
    assert summary["program_means_pct"] == pytest.approx({"a": 20, "b": 0})
    assert summary["mean_reduction_pct"] == pytest.approx(10)
    assert summary["mean_reduction_W_per_bin"] == pytest.approx(1)


def test_score_excludes_t_at_5ms_and_uses_the_first_later_slot():
    power = np.zeros((12, 2))
    guess = np.full_like(power, 100.0)
    guess[10:, 1] = [3, 4]
    np.testing.assert_array_equal(np.flatnonzero(floor.score_rows(len(power))), [10, 11])
    assert floor.arm_rmse(Arm(guess), (), power, slice(1, None)) == pytest.approx(np.sqrt(12.5))


def test_truth_resumes_only_completed_hash_matching_programs(tmp_path, monkeypatch):
    stack = replace(model.load(cost.STACK), grid=(2, 2))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    plan = {p: {"split": s, "slots": 12, "trace_sha256": p}
            for p, s in (("train-program", "train"), ("cal-program", "cal"))}
    workloads = {p: ({"tag": p}, None) for p in plan}
    pilot = {"inputs_sha256": {}}
    monkeypatch.setattr(truth, "load_batch", lambda: (pilot, {}, stack, sites, (1, 1), plan, workloads))
    monkeypatch.setattr(truth, "pinned_solver", lambda _: ("fake", {}))
    monkeypatch.setattr(truth, "CODE", ())
    peak = tmp_path / "memory.peak"
    peak.write_text("1234")
    monkeypatch.setattr(truth, "PEAK_FILE", peak)
    calls = []

    def solve(work, stack, sites, power, bins, slots, grid, exe):
        p = power["tag"]
        calls.append(p)
        if p == "cal-program" and calls.count(p) == 1:
            (work / "partial.bin").write_bytes(b"partial")
            raise RuntimeError("synthetic solver failure")
        rows = slots * grid.m
        return np.full((rows, len(sites)), 300.0), {
            "planned_rows": rows, "observed_rows_by_die": {"top": rows, "bot": rows},
            "step_s": grid.step, "site_reduction_exact": True,
        }

    monkeypatch.setattr(cost, "run_resolution", solve)
    out = tmp_path / "batch"
    out.mkdir()
    with pytest.raises(SystemExit, match="some truth units failed"):
        truth.run(out)
    assert (out / "train-program.npz").is_file()
    assert not (out / "cal-program.npz").exists()
    first_run = json.loads((out / "record.json").read_bytes())
    assert first_run["complete"] is False
    assert first_run["units"]["cal-program"]["scratch_bytes_at_failure"] == len(b"partial")
    with pytest.raises(ValueError, match="incomplete truth"):
        floor.load_truth(out)
    truth.run(out)
    assert calls == ["train-program", "cal-program", "cal-program"]
    _, _, raw, _, _ = floor.load_truth(out)
    assert set(raw) == set(plan)
    truth.run(out)
    assert len(calls) == 3
    file = out / "train-program.npz"
    first = manifest.file_sha256(file)
    file.write_bytes(file.read_bytes() + b"changed")
    assert manifest.file_sha256(file) != first
    with pytest.raises(ValueError, match="pinned SHA-256"):
        truth.run(out)


def test_mean_and_full_rule_flags_differ_and_absolute_bound_has_its_own_scale():
    # GF-1/GF-3: +25% mean with a negative lower bound reaches the mean but not the rule; watts may disagree in sign.
    summary = floor.summarize({"a": [floor.pair(1, 0.2), floor.pair(1, 0.2)], "b": [floor.pair(10, 10.5)] * 2,
                               "c": [floor.pair(1, 0.6)] * 2, "d": [floor.pair(10, 11)] * 2})
    assert summary["mean_reaches_10pct"] and not summary["clears_dry_10pct_rule"]
    assert summary["mean_reduction_pct"] > 0 > summary["mean_reduction_W_per_bin"]
    assert summary["lower_95_W_per_bin_program_bootstrap"] < 0
