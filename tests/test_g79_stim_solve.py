"""Unit tests for G79 Amendment 2 stimulus truth runner (`stim_solve.py`), no solver invoked."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.g79.dry import cost, deck, deck_solve, excite_probe, floor, stim_solve, truth
from opentsense import manifest
from opentsense.stack import model


def _synthetic_basis(n_bins=6, rank=5):
    rng = np.random.default_rng(79)
    p0 = np.concatenate([np.full(n_bins, 0.05), np.full(n_bins, 0.50)])
    q_mat, _ = np.linalg.qr(rng.normal(size=(n_bins, rank)))
    d_full = np.vstack([np.zeros((n_bins, rank)), q_mat])
    return p0, d_full


def _make_synthetic_env(tmp_path, *, preamble_slots=3, stim_slots=20, dwell_slots=(4, 8)):
    stack = model.load(cost.STACK)
    dies = tuple(d.name for d in stack.dies)
    sites = np.array([[0, 10, 10], [1, 30, 30]], dtype=np.int64)
    p0, basis_d = _synthetic_basis(n_bins=6, rank=5)
    p0_sha = deck_solve.array_sha256(p0)
    d_sha = deck_solve.array_sha256(basis_d)

    # Write a synthetic step-deck-v1 plan.json + loads.npz compatible with deck_solve.load_plan.
    deck_dir = tmp_path / "step-deck-v1"
    deck_dir.mkdir(parents=True)
    prior_mock = type("Prior", (), {"coefficients": lambda self, x: np.linalg.lstsq(basis_d, x, rcond=None)[0]})()
    powers, meta = deck.build_loads(
        p0,
        basis_d,
        prior_mock,
        preamble_slots=preamble_slots,
        step_slots=2,
        p0_sha=p0_sha,
        d_sha=d_sha,
    )
    arrays = {
        "P0": np.ascontiguousarray(p0, dtype="<f8"),
        "D": np.ascontiguousarray(basis_d, dtype="<f8"),
        "q": np.ascontiguousarray(deck_solve.STEP_Q, dtype="<f8"),
        "sites": sites,
        "dies": np.array(dies),
    }
    for name, pm in powers.items():
        arrays[f"{name}_top_W"] = np.ascontiguousarray(pm["top"], dtype="<f8")
        arrays[f"{name}_bot_W"] = np.ascontiguousarray(pm["bot"], dtype="<f8")
    loads_path = deck_dir / deck_solve.LOADS_FILE
    np.savez_compressed(loads_path, **arrays)
    stack_rel = cost.STACK.relative_to(cost.ROOT).as_posix()
    plan_doc = {
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "grid_xy": list(stack.grid),
        "dies": list(dies),
        "bins_yx": [2, 3],
        "sites": sites.tolist(),
        "slot_s": deck_solve.GRID.dt,
        "step_s": deck_solve.GRID.step,
        "preamble_slots": preamble_slots,
        "step_slots": 2,
        "total_slots": preamble_slots + 2,
        "planned_rows": (preamble_slots + 2) * deck_solve.GRID.m,
        "image_id_expected_at_launch": cost.IMAGE_ID,
        "ice_commit": cost.ICE_COMMIT,
        "p0_sha256": p0_sha,
        "d_sha256": d_sha,
        "step_q_W": list(deck_solve.STEP_Q),
        "loads_file": deck_solve.LOADS_FILE,
        "loads_sha256": manifest.file_sha256(loads_path),
        "units": meta,
        "train_programs": ["synthetic"],
        "inputs_sha256": {stack_rel: manifest.file_sha256(cost.STACK)},
    }
    plan_path = deck_dir / deck_solve.PLAN_FILE
    deck_solve.write_json_atomic(plan_doc, plan_path)
    plan_sha = manifest.file_sha256(plan_path)

    # Generate matching stimulus_sha256 hashes for designs[3].
    n_bins = len(p0) // 2
    amp = excite_probe.LEVEL_FRACTION * np.abs(np.asarray(deck_solve.STEP_Q))
    stim_hashes = []
    for seed in stim_solve.SEEDS:
        u = np.ascontiguousarray(
            excite_probe.dwell_stimulus(p0[n_bins:], basis_d[n_bins:], amp, stim_slots, dwell_slots, seed),
            dtype="<f8",
        )
        stim_hashes.append(deck_solve.array_sha256(u))

    probe_doc = {
        "stimulus": {"a_W": amp.tolist(), "slots": stim_slots},
        "designs": [
            {},
            {},
            {},
            {
                "units": len(stim_solve.SEEDS),
                "dwell_slots": list(dwell_slots),
                "seeds": list(stim_solve.SEEDS),
                "stimulus_sha256": stim_hashes,
                "gain_rel_err_A_exact": [0.01, 0.015, 0.02, 0.025, 0.03],
            },
        ],
    }
    probe_path = tmp_path / "excite-probe-v3.json"
    deck_solve.write_json_atomic(probe_doc, probe_path)
    probe_sha = manifest.file_sha256(probe_path)

    peak_file = tmp_path / "memory.peak"
    peak_file.write_text("12345678\n", encoding="ascii")

    return {
        "stack": stack,
        "dies": dies,
        "sites": sites,
        "p0": p0,
        "basis_d": basis_d,
        "p0_sha": p0_sha,
        "d_sha": d_sha,
        "deck_dir": deck_dir,
        "plan_sha": plan_sha,
        "probe_path": probe_path,
        "probe_sha": probe_sha,
        "stim_hashes": stim_hashes,
        "peak_file": peak_file,
        "preamble_slots": preamble_slots,
        "stim_slots": stim_slots,
        "dwell_slots": dwell_slots,
    }


def _patch_fake_solver(monkeypatch, *, fail_units=()):
    calls = []
    fake_exe = Path(__file__).resolve()
    monkeypatch.setattr(truth, "pinned_solver", lambda pilot: (fake_exe, {}))

    def fake_run_resolution(work, stack, sites, power, bins_yx, n_slots, grid, executable):
        calls.append((n_slots, deck_solve.array_sha256(power["bot"])))
        # Identify unit from Scratch prefix `.scratch-<name>-...`
        unit_name = work.name.split("-")[1]
        if unit_name in fail_units:
            raise RuntimeError(f"injected solver failure for {unit_name}")
        n_rows = n_slots * grid.m
        # Deterministic finite temperature response driven by buried total power
        bot_tot = np.repeat(power["bot"].sum(axis=1), grid.m)
        temps = stack.ambient_K + np.column_stack([0.5 * bot_tot + 0.1 * i for i in range(len(sites))])
        return temps, {
            "step_s": grid.step,
            "planned_rows": n_rows,
            "observed_rows_by_die": {d.name: n_rows for d in stack.dies},
            "conversion_s": 0.01,
            "solve_s": 0.02,
            "parse_s": 0.01,
            "scratch_peak_bytes": 1024,
            "site_reduction_exact": True,
            "solver_peak_rss": ["10 MB"],
        }

    monkeypatch.setattr(cost, "run_resolution", fake_run_resolution)
    return calls


def test_real_pinned_preflight_matches_probe_v3_and_layout():
    """Verify real pinned step-deck-v1 P0/D + excite-probe-v3.json reproduce all 6 stimulus hashes and nonnegativity."""
    summary = stim_solve.preflight()
    assert summary["ok"] is True
    assert summary["probe_sha256"] == stim_solve.PROBE_SHA256
    assert summary["p0_sha256"] == deck_solve.P0_SHA256
    assert summary["d_sha256"] == deck_solve.D_SHA256
    assert set(summary["units"]) == set(stim_solve.UNIT_NAMES)

    _, design_row, _ = stim_solve.load_probe_spec()
    _, _, p0, basis_d, _, _, _ = stim_solve.load_pinned_basis()
    unit_powers, unit_stim_u, unit_meta = stim_solve.build_stimulus_units(p0, basis_d, design_row["stimulus_sha256"])

    n_bins = len(p0) // 2
    for idx, name in enumerate(stim_solve.UNIT_NAMES):
        meta = unit_meta[name]
        assert meta["preamble_slots"] == 620
        assert meta["stim_slots"] == 1040
        assert meta["total_slots"] == 1660
        assert meta["planned_rows"] == 6640
        assert meta["stimulus_sha256"] == design_row["stimulus_sha256"][idx]
        assert min(meta["unit_nonzero_share"]) >= stim_solve.MIN_NONZERO_SHARE
        assert unit_powers[name]["top"].shape == (1660, n_bins)
        assert unit_powers[name]["bot"].shape == (1660, n_bins)
        assert np.all(unit_powers[name]["bot"] >= 0.0)
        assert np.array_equal(unit_powers[name]["top"][:620], unit_powers[name]["top"][620:1240])
        assert np.allclose(unit_powers[name]["bot"][:620], p0[n_bins:], rtol=0, atol=0)
        assert unit_stim_u[name].shape == (1040, 5)


def test_hash_mismatch_refused_before_any_solve(tmp_path, monkeypatch):
    env = _make_synthetic_env(tmp_path)
    calls = _patch_fake_solver(monkeypatch)

    # Tamper one unit's expected stimulus_sha256 in the probe record
    probe_doc = json.loads(env["probe_path"].read_text(encoding="utf-8"))
    probe_doc["designs"][3]["stimulus_sha256"][2] = "0" * 64
    deck_solve.write_json_atomic(probe_doc, env["probe_path"])
    tampered_sha = manifest.file_sha256(env["probe_path"])

    with pytest.raises(ValueError, match="stimulus_sha256"):
        stim_solve.solve(
            tmp_path / "out_bad_hash",
            probe_path=env["probe_path"],
            probe_sha=tampered_sha,
            step_deck_dir=env["deck_dir"],
            step_deck_plan_sha=env["plan_sha"],
            p0_sha=env["p0_sha"],
            d_sha=env["d_sha"],
            preamble_slots=env["preamble_slots"],
            stim_slots=env["stim_slots"],
            dwell_slots=env["dwell_slots"],
            deck_preamble_slots=env["preamble_slots"],
            deck_step_slots=2,
            min_nonzero_share=0.0,
            peak_file=env["peak_file"],
        )
    assert calls == []


def _common_kwargs(env):
    return {
        "probe_path": env["probe_path"],
        "probe_sha": env["probe_sha"],
        "step_deck_dir": env["deck_dir"],
        "step_deck_plan_sha": env["plan_sha"],
        "p0_sha": env["p0_sha"],
        "d_sha": env["d_sha"],
        "preamble_slots": env["preamble_slots"],
        "stim_slots": env["stim_slots"],
        "dwell_slots": env["dwell_slots"],
        "deck_preamble_slots": env["preamble_slots"],
        "deck_step_slots": 2,
        "min_nonzero_share": 0.0,
        "peak_file": env["peak_file"],
    }


def test_resume_skips_only_hash_matched_units_and_rejects_corrupted_unit(tmp_path, monkeypatch):
    env = _make_synthetic_env(tmp_path)
    calls = _patch_fake_solver(monkeypatch)
    out = tmp_path / "stim-v1"
    common = _common_kwargs(env)

    # First run: solve s100 and s101 only.
    rec1 = stim_solve.solve(out, units="s100,s101", **common)
    assert rec1["complete"] is False
    assert len(calls) == 2
    assert set(rec1["units"]) == {"s100", "s101"}
    with np.load(out / "s100.npz", allow_pickle=False) as arr:
        expected_rows = (env["preamble_slots"] + env["stim_slots"]) * deck_solve.GRID.m
        assert arr["temperature_K"].shape == (expected_rows, len(env["sites"]))
        assert arr["stimulus_u"].shape == (env["stim_slots"], 5)
        expected_samples = env["preamble_slots"] * deck_solve.GRID.m + deck_solve.GRID.sample_rows(env["stim_slots"])
        expected_lagged = floor.slot_truth(arr["temperature_K"] - env["stack"].ambient_K)[expected_samples]
        assert np.array_equal(arr["lagged_slot_rise_K"], expected_lagged)

    # Second run over all 6 units: s100 and s101 must be skipped, only s102..s105 solved.
    rec2 = stim_solve.solve(out, **common)
    assert rec2["complete"] is True
    assert len(calls) == 6
    assert set(rec2["units"]) == set(stim_solve.UNIT_NAMES)

    # Third run on completed dir: zero solver calls.
    rec3 = stim_solve.solve(out, **common)
    assert rec3["complete"] is True
    assert len(calls) == 6

    # Corrupt s100.npz bytes: resume must refuse immediately instead of skipping.
    (out / "s100.npz").write_bytes(b"corrupted-archive")
    with pytest.raises(ValueError, match="pinned SHA-256"):
        stim_solve.solve(out, **common)


def test_failed_unit_is_recorded_and_does_not_stop_other_units(tmp_path, monkeypatch):
    env = _make_synthetic_env(tmp_path)
    out = tmp_path / "stim-fail"
    common = _common_kwargs(env)

    calls1 = _patch_fake_solver(monkeypatch, fail_units=("s102",))
    with pytest.raises(SystemExit):
        stim_solve.solve(out, **common)

    # All 6 units were attempted; 5 succeeded and s102 recorded as failed.
    assert len(calls1) == 6
    rec = json.loads((out / stim_solve.RECORD_FILE).read_text(encoding="utf-8"))
    assert rec["complete"] is False
    assert rec["units"]["s102"]["state"] == "failed"
    assert "injected solver failure" in rec["units"]["s102"]["error"]
    for ok_unit in ("s100", "s101", "s103", "s104", "s105"):
        assert rec["units"][ok_unit]["state"] == "done"
        assert (out / f"{ok_unit}.npz").is_file()
    assert not (out / "s102.npz").exists()

    # Resume with solver healthy: ONLY s102 is solved, and the batch completes.
    calls2 = _patch_fake_solver(monkeypatch, fail_units=())
    rec_done = stim_solve.solve(out, **common)
    assert len(calls2) == 1
    assert rec_done["complete"] is True
    assert rec_done["units"]["s102"]["state"] == "done"
    assert len(rec_done["units"]["s102"]["attempts"]) == 2
