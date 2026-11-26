"""G79 cost probe smoke with real tiny decks and synthetic emulator output."""

from dataclasses import replace
from subprocess import CompletedProcess

import numpy as np
import pytest

from gates.g79.dry import cost
from opentsense.estimate.trace import SlotGrid
from opentsense.stack import model


@pytest.fixture
def tiny_stack():
    return replace(model.load(cost.STACK), grid=(4, 3))


def fake_emulator(n_maps, temperatures):
    def run(args, *, cwd, **_):
        deck = (cwd / args[1]).read_text()
        assert "transient step 1.250000e-04, slot 1.250000e-04" in deck
        for die, grid in temperatures.items():
            with (cwd / f"tmap_{die}.txt").open("w") as stream:
                for i in range(n_maps):
                    stream.write(f"% map {i}\n")
                    np.savetxt(stream, grid + i, fmt="%.2f")
        progress = "".join(f"Time slot {i}: |---->| 0.000s\n" for i in range(1, 9))
        return CompletedProcess(args, 0, "\nEmulation took 0.001 sec\nPeak memory usage: 3.00 MB\n", progress)
    return run


def run_tiny(tmp_path, monkeypatch, stack, n_maps):
    base = np.arange(12).reshape(3, 4)
    monkeypatch.setattr(cost.subprocess, "run", fake_emulator(n_maps, {"top": 300 + base, "bot": 400 + base}))
    sites = np.array([[1, 0, 0], [0, 1, 3], [1, 2, 1]])  # interleaved dies and asymmetric sites
    power = {"top": np.ones((2, 2)), "bot": np.ones((2, 2))}
    return cost.run_resolution(tmp_path, stack, sites, power, (1, 2), 2, SlotGrid(cost.SLOT_S, cost.STEPS_S[0]),
                               "3D-ICE-Emulator")


def test_cost_probe_counts_rows_against_the_plan(tmp_path, monkeypatch, tiny_stack):
    _, stage = run_tiny(tmp_path, monkeypatch, tiny_stack, 8)
    assert stage["planned_rows"] == 8
    assert stage["observed_rows_by_die"] == {"top": 8, "bot": 8}
    assert stage["scratch_peak_bytes"] > stage["scratch_after_conversion_bytes"] > 0
    assert all(stage[key] >= 0 for key in ("conversion_s", "solve_s", "parse_s"))


def test_cost_probe_streams_sites_equal_to_the_full_readback(tmp_path, monkeypatch, tiny_stack):
    temps, stage = run_tiny(tmp_path, monkeypatch, tiny_stack, 8)
    assert stage["site_reduction_exact"] is True
    np.testing.assert_array_equal(temps, np.array([400, 307, 409]) + np.arange(8)[:, None])


@pytest.mark.parametrize("written", [7, 9])
def test_cost_probe_refuses_wrong_rows_even_if_emulator_reports_success(tmp_path, monkeypatch, tiny_stack, written):
    with pytest.raises(ValueError, match=r"expected \d+ for 8 Tmaps|outside planned 8 x"):
        run_tiny(tmp_path, monkeypatch, tiny_stack, written)


def test_cost_probe_refuses_a_wrong_site_reduction(tmp_path, monkeypatch, tiny_stack):
    reader = cost.read_tmap_sites

    def wrong(*args):
        return reader(*args) + 1

    monkeypatch.setattr(cost, "read_tmap_sites", wrong)
    with pytest.raises(ValueError, match="streamed sites differ"):
        run_tiny(tmp_path, monkeypatch, tiny_stack, 8)


def test_step_difference_aligns_row_ends_and_includes_5ms_in_early_rows():
    grids = [SlotGrid(cost.SLOT_S, h) for h in cost.STEPS_S]
    coarse = np.zeros((48, 2))
    fine = np.full((96, 2), 100.0)
    fine[1:80:2] = [1, -2]
    fine[81::2] = [3, -4]
    compare = cost.step_difference(coarse, fine, *grids)
    assert compare == {"first_5ms": {"rows": 40, "rms_K": [1, 2], "max_abs_K": [1, 2]},
                       "after_5ms": {"rows": 8, "rms_K": [3, 4], "max_abs_K": [3, 4]}}


def test_expanding_power_preserves_bin_watts_and_holds_each_slot():
    power = {"top": np.array([[3., 9.], [6., 18.]])}
    mapped = cost.mapped_power(power, (1, 2), (4, 3), 2)["top"]
    np.testing.assert_array_equal(mapped.reshape(4, 3, 2, 2).sum(axis=(1, 3)), power["top"].repeat(2, axis=0))
