"""G79 warm preamble and steady-reference checks without invoking a solver."""

import json
from dataclasses import replace
from subprocess import CompletedProcess

import numpy as np
import pytest

from gates.g79.dry import cost, truth
from gates.g79.dry import preamble_pilot as pilot
from opentsense import manifest
from opentsense.stack import model


def test_train_mean_is_slot_weighted_and_excludes_calibration():
    plan = {"a": {"split": "train", "slots": 1}, "b": {"split": "train", "slots": 2},
            "cal": {"split": "cal", "slots": 1}}
    workloads = {"a": ({"bot": np.array([[1., 2.]])}, None),
                 "b": ({"bot": np.array([[3., 6.], [8., 10.]])}, None),
                 "cal": ({"bot": np.array([[100., 200.]])}, None)}
    np.testing.assert_array_equal(pilot.train_mean(plan, workloads)["bot"], [4., 6.])


def test_transient_passes_the_lift_unchanged_and_prepends_full_slots(monkeypatch, tmp_path):
    stack = model.load(cost.STACK)
    sites = np.array([[0, 1, 2]])
    power = {"top": np.array([[1., 2.], [3., 4.]]), "bot": np.array([[8., 9.], [10., 11.]])}
    mean = {"top": np.array([10., 20.]), "bot": np.array([5., 6.])}

    def run(work, st, si, extended, bins, slots, grid, exe):
        assert (work, bins, slots, grid, exe) == (tmp_path, (1, 2), 5, truth.GRID, "fake")
        assert st is stack and si is sites
        for die, expected in power.items():
            np.testing.assert_array_equal(extended[die][:3], np.tile(mean[die], (3, 1)))
            np.testing.assert_array_equal(extended[die][3:], expected)
        return "ran"

    monkeypatch.setattr(cost, "run_resolution", run)
    assert pilot.run_transient(stack, sites, mean, (1, 2), "fake", power, 2, 3, tmp_path) == "ran"


def test_handoff_is_last_prefix_row_and_workload_slices_align():
    m = truth.GRID.m
    w = 2 * m
    common = np.arange(2 * w).reshape(w, 2) + 320.0
    steady = np.array([310., 314.])
    short = np.r_[np.full((m - 1, 2), 300.0), [steady - 0.04], common]
    long = np.r_[np.full((2 * m - 1, 2), 305.0), [steady - 0.01], common + 0.02]
    output = pilot.compare(short, long, steady, 2, prefixes=(1, 2))
    assert output["handoff_row_zero_based"] == [m - 1, 2 * m - 1]
    assert output["first_workload_row_zero_based"] == [m, 2 * m]
    assert output["workload_rows"] == w
    np.testing.assert_allclose(output["handoff_minus_steady_K"], [[-0.04, -0.04], [-0.01, -0.01]])
    np.testing.assert_allclose(output["workload_max_abs_difference_by_site_K"], [0.02, 0.02])
    assert output["pass"]


@pytest.mark.parametrize("change_at", ["handoff", "first_workload", "last_workload"])
@pytest.mark.parametrize("difference", [0.05, 0.051])
def test_threshold_catches_handoff_and_entire_aligned_trace(change_at, difference):
    m = truth.GRID.m
    short = np.full((2 * m, 2), 300.)
    long = np.full((3 * m, 2), 300.)
    idx = {"handoff": m - 1, "first_workload": m, "last_workload": -1}[change_at]
    short[idx, 1] += difference
    assert not pilot.compare(short, long, np.full(2, 300.), 1, prefixes=(1, 2))["pass"]


def test_compare_refuses_missing_solver_row():
    m = truth.GRID.m
    with pytest.raises(ValueError, match="rows do not match"):
        pilot.compare(np.zeros((2 * m - 1, 1)), np.zeros((3 * m, 1)), np.zeros(1), 1, prefixes=(1, 2))


@pytest.mark.parametrize("solver_error", [False, True])
def test_steady_uses_the_same_lift_and_checks_solver_errors(tmp_path, monkeypatch, solver_error):
    stack = replace(model.load(cost.STACK), grid=(4, 2))
    sites = np.array([[1, 1, 2], [0, 0, 0]])
    mean = {"top": np.array([4., 8.]), "bot": np.array([12., 16.])}

    def fake(args, *, cwd, **_):
        deck = (cwd / args[1]).read_text(encoding="utf-8")
        assert "steady ;" in deck
        assert "transient step" not in deck
        assert deck.count(", final )") == 2
        assert "power values 1.000000000e+00 ;" in (cwd / "top.flp").read_text(encoding="utf-8")
        assert "power values 4.000000000e+00 ;" in (cwd / "bot.flp").read_text(encoding="utf-8")
        field = np.arange(8).reshape(2, 4)
        np.savetxt(cwd / "tmap_top.txt", 310 + field)
        np.savetxt(cwd / "tmap_bot.txt", 320 + field)
        stdout = "Solve took 0.01000 sec\nEmulation took 0.100 sec\nPeak memory usage: 3.00 MB\n"
        stderr = "Error (-1) while solving linear system\n" if solver_error else ""
        return CompletedProcess(args, 0, stdout, stderr)

    monkeypatch.setattr(pilot.subprocess, "run", fake)
    if solver_error:
        with pytest.raises(RuntimeError, match="Error"):
            pilot.run_steady(stack, sites, mean, (1, 2), "fake", tmp_path)
    else:
        actual, stage = pilot.run_steady(stack, sites, mean, (1, 2), "fake", tmp_path)
        np.testing.assert_array_equal(actual, [[326, 310]])
        assert stage["observed_rows_by_die"] == {"top": 1, "bot": 1}
        assert stage["solver_peak_rss"] == ["3.00 MB"]


def test_resume_preserves_failure_cost_and_reuses_only_verified_runs(tmp_path, monkeypatch):
    stack = model.load(cost.STACK)
    sites = np.array([[1, 1, 2], [0, 0, 0]])
    bins = (1, 1)
    plan = {"train": {"split": "train", "slots": 2}, "depthconv": {"split": "cal", "slots": 1}}
    workloads = {p: ({"top": np.ones((v["slots"], 1)), "bot": np.ones((v["slots"], 1))}, None)
                 for p, v in plan.items()}
    record_seed = {"program": "depthconv", "complete": True, "inputs_sha256": {}}
    monkeypatch.setattr(truth, "load_batch", lambda: (record_seed, {}, stack, sites, bins, plan, workloads))
    monkeypatch.setattr(truth, "CODE", ())
    monkeypatch.setattr(truth, "pinned_solver", lambda _: ("fake", {}))
    for path in ("memory.peak", "memory.current"):
        (tmp_path / path).write_text("1234", encoding="ascii")
    monkeypatch.setattr(truth, "PEAK_FILE", tmp_path / "memory.peak")
    monkeypatch.setattr(pilot, "MEMORY_CURRENT", tmp_path / "memory.current")
    calls = []

    def stage(rows):
        return np.full((rows, 2), 310.), {"planned_rows": rows, "observed_rows_by_die": {"top": rows, "bot": rows}}

    def steady(*_):
        calls.append("steady")
        return stage(1)

    def transient(work, stack, sites, power, bins, slots, grid, exe):
        calls.append(slots)
        if slots == 801 and calls.count(801) == 1:
            (work / "partial").write_bytes(b"partial output")
            raise RuntimeError("simulated failure")
        return stage(slots * grid.m)

    monkeypatch.setattr(pilot, "run_steady", steady)
    monkeypatch.setattr(cost, "run_resolution", transient)
    with pytest.raises(RuntimeError, match="simulated failure"):
        pilot.run(tmp_path)
    record = json.loads((tmp_path / "record.json").read_bytes())
    failure = record["runs"]["400ms"][0]
    assert record["complete"] is False
    assert failure["state"] == "failed"
    assert failure["scratch_bytes_at_failure"] == len(b"partial output")
    assert failure["sampled_run_cgroup_peak_bytes"] == 1234
    assert failure["wall_s"] >= 0
    assert pilot.run(tmp_path)
    assert pilot.run(tmp_path)
    assert calls == ["steady", 621, 801, 801]
    record = json.loads((tmp_path / "record.json").read_bytes())
    assert record["complete"] is True
    assert [a["state"] for a in record["runs"]["400ms"]] == ["failed", "done"]
    artifact = tmp_path / "310ms.npy"
    assert manifest.file_sha256(artifact) == record["runs"]["310ms"][-1]["sites_sha256"]
    artifact.write_bytes(b"changed")
    with pytest.raises(ValueError, match="pinned SHA"):
        pilot.run(tmp_path)
