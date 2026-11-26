"""Checks for the dry inventory, causal source order and G84 power geometry."""

import json
import math
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest

from gates.g79.dry.traces import check_idle_captures, g84_split
from gates.g84.make_cases import CPU_BLOCK_W, TPU_BLOCK_W, resample
from opentsense.estimate.trace import SlotGrid
from opentsense.estimate.workload import (
    PowerLayout,
    dry_programs,
    duty_cycle,
    g84_layout,
    program_trace,
    sleep_report_indices,
    timeline_counts,
    toggle_power,
)

ROOT = Path(__file__).resolve().parents[1]
GRID = SlotGrid(0.5e-3, 0.125e-3)
CLOCK_PS, WINDOW_CYCLES = 900, 1000


def test_g84_bins_match_cell_map_aggregation():
    active = np.zeros((60, 60), dtype=bool)
    active[20:40, 20:40] = True
    w1 = np.arange(1.0, 1025.0).reshape(32, 32)
    layout = g84_layout(active, w1, 0.4, TPU_BLOCK_W, 10, resample)

    # G84 make_cases.py:109-113, with an asymmetric regional distribution.
    share = np.arange(1.0, 17.0).reshape(4, 4)
    share /= share.sum()
    dark = np.where(active, 0.0, 0.4 / (~active).sum())
    cpu, top = dark.copy(), dark.copy()
    cpu[20:40, 20:40] += np.kron(share, np.ones((5, 5))) * CPU_BLOCK_W / 25
    tpu = resample(w1, 20)
    top[20:40, 20:40] += tpu / tpu.sum() * TPU_BLOCK_W
    expected = [field.reshape(10, 6, 10, 6).sum((1, 3)).ravel() for field in (top, cpu)]
    np.testing.assert_allclose(layout.top_W, expected[0], rtol=1e-14)
    np.testing.assert_allclose(CPU_BLOCK_W * share.ravel() @ layout.cpu_regions + layout.dark_W,
                               expected[1], rtol=1e-14)


def test_source_map_preserves_order_across_a_repeat_and_a_slot_edge():
    # Test layout sends each of the sixteen row-major regions to its own bin.
    layout = PowerLayout(np.zeros(16), np.eye(16), np.full(16, 0.25))
    toggles = np.zeros((600, 16), dtype=int)
    toggles[:540, 3] = 1
    toggles[540:, 11] = 1
    sleep = np.zeros((2, 16))
    sleep[:, 7] = [0.2, 0.3]
    out = program_trace(toggle_power(toggles, 1.0), sleep, [3, 8], layout, GRID, CLOCK_PS, WINDOW_CYCLES,
                        [700, 600, 580])
    np.testing.assert_array_equal(out["phase_boundaries_cycles"], [0, 700000, 1300000, 1880000])
    np.testing.assert_array_equal(out["source_first"], [0, 555, 1111])
    np.testing.assert_array_equal(out["source_stop"], [556, 1112, 1667])
    np.testing.assert_array_equal(out["source_window_rows"][598:602], [598, 599, 0, 1])
    np.testing.assert_array_equal(out["source_window_rows"][698:704], [98, 99, 3, 8, 3, 8])
    np.testing.assert_array_equal(out["source_window_sleep"][698:704], [False, False, True, True, True, True])
    assert not out["source_window_sleep"][1300]
    assert out["source_window_rows"][1300] == 0
    assert out["dropped_ps"] == 192_000_000


def test_cpu_slot_totals_vary_under_duty_cycling():
    layout = PowerLayout(np.full(16, 0.4 / 16), np.eye(16), np.full(16, 0.25))
    phases = duty_cycle(900_000, np.random.default_rng(4))
    trace = program_trace(toggle_power(np.ones((3, 16)), 1.2), np.full((1, 16), 0.3 / 16), [28],
                          layout, GRID, CLOCK_PS, WINDOW_CYCLES, phases)
    total = trace["rail_W"][:, 1]
    assert total.std() / total.mean() > 0.1
    assert total.min() == pytest.approx(0.7)
    assert total.max() == pytest.approx(1.6)


def test_seeded_phases_are_whole_windows_and_cover_at_least_200_ms():
    a = duty_cycle(900_000, np.random.default_rng(79))
    b = duty_cycle(900_000, np.random.default_rng(79))
    np.testing.assert_array_equal(a, b)
    assert a.sum() * 900_000 >= 200_000_000_000 > a[:-1].sum() * 900_000
    assert np.all((a * 900_000 >= 2_000_000_000 - 450_000) & (a * 900_000 <= 50_000_000_000 + 450_000))


def test_idle_sleep_selection_excludes_windows_crossing_phase_boundaries():
    selected = sleep_report_indices([0, 1000, 2000, 3000, 4000], [0, 1500, 3500, 5000], 1000)
    np.testing.assert_array_equal(selected, [2])


def test_scaled_g81b_window_energies_survive_the_slot_integration():
    base = ROOT / "gates/g81b"
    record = json.loads((base / "record/result.json").read_bytes())["programs"]["crc32"]
    run = base / "runs/main"
    power_files = [run / "crc32" / "power" / f"w{i:03d}.txt" for i in range(record["windows_powered"])]
    if not (run / "crc32" / "timeline.csv").is_file() or not all(path.is_file() for path in power_files):
        pytest.skip("G81b CRC32 run artifacts are required for the recorded energy check")
    counts = timeline_counts("crc32", {"crc32": "train"}, run, WINDOW_CYCLES, record["run"]["cycles"] + 1)
    layout = PowerLayout(np.zeros(16), np.eye(16), np.zeros(16))
    sampled = []
    for path in power_files:
        with path.open(encoding="utf-8") as report:
            total = next(line.split() for line in report if line.startswith("Total "))
        sampled.append(float(total[1]) + float(total[2]))
    mean_W = record["dyn_W"]["mean"]
    sleep = np.full((2, 16), 0.002 / 16)
    phases = [len(counts) + 10, 1300]
    trace = program_trace(toggle_power(counts, mean_W), sleep, [1, 4], layout, GRID, CLOCK_PS, WINDOW_CYCLES, phases)

    # Sum the G84-scaled G81b window energies independently over the kept span,
    # with exact integer-ps overlap. The fixture uses scale 1 for easier comparison.
    window_ps = WINDOW_CYCLES * CLOCK_PS
    support_ps = len(trace["bot_W"]) * 500_000_000
    used_ps = np.clip(support_ps - np.arange(sum(phases)) * window_ps, 0, window_ps)
    active_W = counts * (mean_W / counts.sum(axis=1).mean())
    window_W = np.vstack([active_W, active_W[:10], np.tile(sleep, (650, 1))])
    expected_J = (used_ps / 1e12) @ window_W
    np.testing.assert_allclose(trace["bot_W"].sum(axis=0) * GRID.dt, expected_J, rtol=1e-13)
    window_s = window_ps / 1e12
    calibration_energy = math.fsum(sampled) * window_s
    dense_mean = trace["source_window_core_W"][:len(counts)].mean()
    assert dense_mean * window_s * len(sampled) == pytest.approx(calibration_energy, rel=1e-13, abs=0)


def test_timeline_rejects_test_program_before_accessing_path():
    with pytest.raises(ValueError, match="outside G84 train/cal"):
        timeline_counts("sealed", {"sealed": "test"}, None, WINDOW_CYCLES, 4001)


def test_timeline_rejects_missing_full_window(tmp_path):
    program = tmp_path / "train"
    program.mkdir()
    path = program / "timeline.csv"
    counts = ",0" * 16
    path.write_text("1000" + counts + "\n3000" + counts + "\n-3500" + counts + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="recorded full windows"):
        timeline_counts("train", {"train": "train"}, tmp_path, WINDOW_CYCLES, 3500)


def test_inventory_refuses_fingerprint_mismatch():
    with pytest.raises(ValueError, match="fingerprint"):
        dry_programs({"sha256": "a"}, {"case_set": {"sha256": "b"}}, None, None)


def test_inventory_refuses_a_relabelled_program_with_the_same_metadata_sha():
    splits = {"train": ["c"], "cal": ["b"], "test": ["a"]}
    with pytest.raises(ValueError, match="split labels"):
        dry_programs({"sha256": "a", "programs_by_split": splits}, {"case_set": {"sha256": "a"}},
                     np.array(["a", "b", "c"]), np.array(["train", "cal", "test"]))


def test_idle_capture_check_refuses_w002_shift_within_the_same_sleep_phase():
    starts = [10000, 18000, 28000, 38000]
    shifted = [10000, 18000, 29000, 38000]
    log = "\n".join(f"WINDOW {i} open cycle={cycle} file=raw_{i:03d}.vcd" for i, cycle in enumerate(starts))
    assert sleep_report_indices(starts, [1670, 18574, 38598], WINDOW_CYCLES).tolist() == [2]
    assert sleep_report_indices(shifted, [1670, 18574, 38598], WINDOW_CYCLES).tolist() == [2]
    check_idle_captures(starts, log)
    with pytest.raises(ValueError, match="WINDOW captures"):
        check_idle_captures(shifted, log)


def test_authenticated_inventory_refuses_test_relabelled_in_both_split_inputs():
    g84 = ROOT / "gates/g84"
    data = json.loads((g84 / "dry/cases.json").read_bytes())
    record = json.loads((g84 / "record/result.json").read_bytes())
    splits = data["programs_by_split"]
    old_train, old_test = splits["train"][0], splits["test"][0]
    splits["train"][0], splits["test"][0] = old_test, old_train
    groups = np.array([name for programs in splits.values() for name in programs])
    labels = np.array([label for label, programs in splits.items() for _ in programs])
    altered = BytesIO()
    np.savez(altered, group=groups, split=labels)

    # The relabelled inputs still agree and retain the registered SHA string.
    assert dry_programs(data, record, groups, labels)[old_test] == "train"
    with pytest.raises(ValueError, match="pinned dry/cases.json"):
        g84_split(json.dumps(data).encode(), altered.getvalue(), record)


def test_authenticated_inventory_refuses_modified_split_archive():
    g84 = ROOT / "gates/g84"
    data = (g84 / "dry/cases.json").read_bytes()
    record = json.loads((g84 / "record/result.json").read_bytes())
    archive = (g84 / "dry/cases.npz").read_bytes()
    _, inventory = g84_split(data, archive, record)
    assert set(inventory.values()) == {"train", "cal"}
    with pytest.raises(ValueError, match="pinned dry/cases.npz"):
        g84_split(data, archive + b"edited", record)
