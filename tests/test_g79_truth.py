"""Truth checkpoint compatibility and warm preamble bookkeeping."""

import json
from dataclasses import replace

import numpy as np
import pytest

from gates.g79.dry import cost, floor, truth
from opentsense import manifest
from opentsense.stack import model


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


def test_warm_truth_keeps_preamble_rows_and_workload_sample_indices(tmp_path, monkeypatch):
    stack = replace(model.load(cost.STACK), grid=(2, 2))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    mean = {"top": np.array([9.]), "bot": np.array([3.])}
    power = {"top": np.full((3, 1), 9.), "bot": np.array([[1.], [3.], [5.]])}
    plan = {"train": {"split": "train", "slots": 3, "trace_sha256": "synthetic"}}
    args = ({"inputs_sha256": {}}, {}, stack, sites, (1, 1), plan, {"train": (power, None)})
    monkeypatch.setattr(truth, "load_batch", lambda: args)
    monkeypatch.setattr(truth, "pinned_solver", lambda _: ("fake", {}))
    monkeypatch.setattr(truth, "warm_start", lambda p, w, pins, ms: (2, mean) if ms else (0, {}))
    monkeypatch.setattr(truth, "CODE", ())
    peak = tmp_path / "memory.peak"
    peak.write_text("100", encoding="ascii")
    monkeypatch.setattr(truth, "PEAK_FILE", peak)
    calls = []

    def solve(work, stack, sites, maps, bins, slots, grid, exe):
        calls.append(slots)
        np.testing.assert_array_equal(maps["bot"][:, 0], [3, 3, 1, 3, 5])
        np.testing.assert_array_equal(maps["top"][:, 0], [9, 9, 9, 9, 9])
        rows = slots * grid.m
        temps = 300 + np.arange(rows * len(sites)).reshape(rows, len(sites))
        return temps, {"planned_rows": rows, "observed_rows_by_die": {"top": rows, "bot": rows},
                       "step_s": grid.step, "site_reduction_exact": True}

    monkeypatch.setattr(cost, "run_resolution", solve)
    truth.run(tmp_path, 310)
    record = json.loads((tmp_path / "record.json").read_bytes())
    assert record["complete"] and record["key"]["preamble_slots"] == 2
    assert record["units"]["train"]["preamble_rows"] == 2 * truth.GRID.m
    with np.load(tmp_path / "train.npz") as a:
        assert a["preamble_rows"].item() == 8
        np.testing.assert_array_equal(a["slot_sample_rows"], [11, 15, 19])
        assert len(a["temperature_K"]) == 20
    truth.run(tmp_path, 310)
    assert calls == [5]
    with pytest.raises(ValueError, match="resume inputs"):
        truth.run(tmp_path)
    with pytest.raises(ValueError, match="new output directory"):
        truth.run(tmp_path / "truth-v1", 310)


def test_test_truth_stage_solves_resumes_and_guards_existing_dirs(tmp_path, monkeypatch):
    stack = replace(model.load(cost.STACK), grid=(2, 2))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    mean = {"top": np.array([9.0]), "bot": np.array([3.0])}
    power = {"top": np.full((3, 1), 9.0), "bot": np.array([[2.0], [4.0], [2.0]])}
    plan = {"synth-t0": {"split": "test", "slots": 3, "trace_sha256": "synth-test-sha"}}
    args = ({"inputs_sha256": {}}, {}, stack, sites, (1, 1), plan, {"synth-t0": (power, None)})
    monkeypatch.setattr(truth, "load_test_batch", lambda td=None: args)
    monkeypatch.setattr(truth, "pinned_solver", lambda _: ("fake", {}))
    monkeypatch.setattr(truth, "warm_start_from_preamble", lambda pins, ms=310: (2, mean))
    monkeypatch.setattr(truth, "CODE", ())
    peak = tmp_path / "memory.peak"
    peak.write_text("200", encoding="ascii")
    monkeypatch.setattr(truth, "PEAK_FILE", peak)
    calls = []

    def solve(work, stack, sites, maps, bins, slots, grid, exe):
        calls.append(slots)
        rows = slots * grid.m
        temps = np.full((rows, len(sites)), 305.0)
        return temps, {"planned_rows": rows, "observed_rows_by_die": {"top": rows, "bot": rows},
                       "step_s": grid.step, "site_reduction_exact": True}

    monkeypatch.setattr(cost, "run_resolution", solve)
    for forbidden in ("truth-v1", "truth-v2"):
        with pytest.raises(ValueError, match="new output directory"):
            truth.run_test(tmp_path / forbidden, 310)
    out = tmp_path / "truth-test"
    out.mkdir()
    truth.run_test(out, 310)
    rec = json.loads((out / "record.json").read_bytes())
    assert rec["complete"] is True and rec["key"]["preamble_slots"] == 2
    assert set(rec["units"]) == {"synth-t0"}
    # Resume is a no-op when complete and unchanged.
    truth.run_test(out, 310)
    assert calls == [5]
