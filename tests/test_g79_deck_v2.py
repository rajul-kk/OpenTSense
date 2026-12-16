"""Unit tests for G79 Amendment 2 freeze, pilot adoption, and full-deck scoring (`deck_v2.py`)."""

import functools
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.g79.dry import (
    cost,
    deck,
    deck_score,
    deck_solve,
    deck_v2,
    floor,
    preamble_pilot,
    stim_solve,
)
from opentsense import manifest

STEP_DECK_V2_DIR = ROOT / "gates/g79/runs/step-deck-v2"


@functools.cache
def _changed_source():
    """Why step-deck-v1's pinned solve code is not what is checked out, or None."""
    rec = stim_solve.STEP_DECK_V1_DIR / deck_solve.RECORD_FILE
    if not rec.exists():
        return "no local G79 step-deck-v1 run (gates/g79/runs is not in git)"
    pinned = json.loads(rec.read_bytes())["key"]["inputs_sha256"]
    changed = [r for p, h in deck_solve.solve_code_pins().items() if pinned.get(r := p.relative_to(cost.ROOT).as_posix()) != h]
    return f"source changed since step-deck-v1 ({', '.join(changed)}); replay at the record's commit" if changed else None


@pytest.fixture(autouse=True, scope="module")
def _recorded_blas_threads():
    # the frozen runs used 2 BLAS threads; deck_v2 sets OPENBLAS_NUM_THREADS at import, too late once pytest has NumPy
    from threadpoolctl import threadpool_limits

    with threadpool_limits(2, user_api="blas"):
        yield


@functools.cache
def _changed_numerics():
    """Why the pinned train basis D does not reproduce here, or None."""
    if (why := _changed_source()) and why.startswith("no local"):
        return why
    try:
        deck_v2._load_train_context()
    except ValueError as e:
        if str(e).startswith("D SHA-256 mismatch"):
            return f"pinned train basis does not reproduce here: {e}"
        raise
    return None


@pytest.fixture
def frozen_source():
    if why := _changed_source():
        pytest.skip(why)


@pytest.fixture
def frozen_numerics():
    if why := _changed_numerics():
        pytest.skip(why)


def test_v1_freeze_reproduces_bit_identically_through_updated_freeze_plants():
    """A15: default `extra_readout_traces=None` reproduces step-deck-v1 plants (C to 1e-9 where D does not)."""
    v1_dir = stim_solve.STEP_DECK_V1_DIR
    v1_doc, _, v1_full, v1_red, v1_sref = deck_solve.load_freeze(v1_dir)

    _, _, stack, _, _, train_plan, train_workloads, train_raw = deck.load_train_from_truth_v2()
    dies = tuple(d.name for d in stack.dies)
    mean = preamble_pilot.train_mean(train_plan, train_workloads)
    p0 = np.concatenate([mean[d] for d in dies])
    p_train = np.vstack([np.column_stack([train_workloads[p][0][d] for d in dies]) for p in train_plan])
    prior = floor.incremental_prior(p_train, p0, np.kron(np.eye(2), np.ones((1, p_train.shape[1] // 2))))
    traces, sensor_ref = deck_score.train_traces(
        train_plan, train_workloads, train_raw, stack.ambient_K, p0, prior, prefix=deck_solve.PREAMBLE_SLOTS
    )

    frozen = deck_score.freeze_plants(traces, train_raw, stack.ambient_K, prefix=deck_solve.PREAMBLE_SLOTS)
    assert frozen["tau1_s"] == v1_doc["tau1_s"]
    assert frozen["poles_s"] == v1_doc["poles_s"]
    assert np.array_equal(sensor_ref, v1_sref)
    assert np.array_equal(frozen["full"].A, v1_full.A)
    assert np.array_equal(frozen["full"].B, v1_full.B)
    assert np.array_equal(frozen["reduced"].A, v1_red.A)
    assert np.array_equal(frozen["reduced"].B, v1_red.B)
    # C is a least-squares fit: bit-identical only on the frozen run's BLAS
    same = np.array_equal if _changed_numerics() is None else (lambda a, b: a.shape == b.shape and np.abs(a - b).max() <= 1e-9 * np.abs(b).max())
    assert same(frozen["full"].C, v1_full.C)
    assert same(frozen["reduced"].C, v1_red.C)


@pytest.mark.usefixtures("frozen_numerics")
def test_stimulus_traces_reach_readout_only_and_preserve_v1_invariants(tmp_path):
    """P0, D, tau1, poles, A, B, and sensor_ref are unchanged by stimulus traces; only C changes."""
    v1_dir = stim_solve.STEP_DECK_V1_DIR
    v1_doc, _, _, _, _ = deck_solve.load_freeze(v1_dir)
    out = tmp_path / "step-deck-v2"

    doc = deck_v2.freeze(out, stim_dir=deck_v2.DEFAULT_STIM_DIR, v1_dir=v1_dir, rebuild_plan=False)
    for k in ("p0_sha256", "d_sha256", "tau1_s", "poles_s", "sensor_ref_sha256", "full_A_sha256", "full_B_sha256", "reduced_A_sha256", "reduced_B_sha256"):
        assert doc[k] == v1_doc[k]
    assert doc["full_C_sha256"] != v1_doc["full_C_sha256"]
    assert doc["reduced_C_sha256"] != v1_doc["reduced_C_sha256"]
    assert manifest.file_sha256(out / deck_solve.PLAN_FILE) == manifest.file_sha256(v1_dir / deck_solve.PLAN_FILE)
    assert manifest.file_sha256(out / deck_solve.LOADS_FILE) == manifest.file_sha256(v1_dir / deck_solve.LOADS_FILE)
    assert len(doc["loo"]["real_programs"]) == 12
    assert len(doc["loo"]["stimulus_units_reported"]) == 6


@pytest.mark.usefixtures("frozen_source")
def test_rebuilt_plan_and_loads_hash_equal_v1(tmp_path, monkeypatch):
    """The freeze's default path rebuilds plan.json and loads.npz and accepts them only if they equal v1's."""
    v1_dir = stim_solve.STEP_DECK_V1_DIR
    calls = []
    real_plan = deck.plan
    monkeypatch.setattr(deck, "plan", lambda *a, **k: (calls.append(a), real_plan(*a, **k))[1])
    _, plan_sha, loads_sha = deck_v2._verify_and_stage_v1_plan(tmp_path / "out", v1_dir)
    assert len(calls) == 1
    assert manifest.file_sha256(tmp_path / "out" / deck_solve.PLAN_FILE) == plan_sha
    assert manifest.file_sha256(tmp_path / "out" / deck_solve.LOADS_FILE) == loads_sha


def test_freeze_refuses_existing_out_dir(tmp_path):
    existing = tmp_path / "step-deck-v2"
    existing.mkdir()
    with pytest.raises(FileExistsError):
        deck_v2.freeze(existing, stim_dir=deck_v2.DEFAULT_STIM_DIR, v1_dir=deck_v2.DEFAULT_V1_DIR)


@pytest.mark.usefixtures("frozen_numerics")
def test_freeze_refuses_incomplete_stim_record_or_mismatched_stimulus_hash(tmp_path):
    src_rec = json.loads((deck_v2.DEFAULT_STIM_DIR / stim_solve.RECORD_FILE).read_text(encoding="utf-8"))

    bad_inc = tmp_path / "stim-incomplete"
    bad_inc.mkdir()
    deck_solve.write_json_atomic({**src_rec, "complete": False}, bad_inc / stim_solve.RECORD_FILE)
    with pytest.raises(ValueError, match="not complete"):
        deck_v2.freeze(tmp_path / "out_inc", stim_dir=bad_inc, v1_dir=deck_v2.DEFAULT_V1_DIR, rebuild_plan=False)
    assert not (tmp_path / "out_inc").exists()

    bad_hash = tmp_path / "stim-badhash"
    bad_hash.mkdir()
    rec_hash = json.loads(json.dumps(src_rec))
    rec_hash["units"]["s100"]["stimulus_sha256"] = "0" * 64
    deck_solve.write_json_atomic(rec_hash, bad_hash / stim_solve.RECORD_FILE)
    with pytest.raises(ValueError, match="stimulus_sha256"):
        deck_v2.freeze(tmp_path / "out_hash", stim_dir=bad_hash, v1_dir=deck_v2.DEFAULT_V1_DIR, rebuild_plan=False)
    assert not (tmp_path / "out_hash").exists()


def _copy_frozen_v2(dst, *, include_pilot_receipt=True):
    dst.mkdir()
    names = [deck_solve.PLAN_FILE, deck_solve.LOADS_FILE, deck_solve.FREEZE_FILE, deck_solve.PLANTS_FILE]
    if include_pilot_receipt:
        names.append(deck_solve.PILOT_RECEIPT_FILE)
    for name in names:
        shutil.copyfile(STEP_DECK_V2_DIR / name, dst / name)


@pytest.mark.usefixtures("frozen_source")
def test_adopt_pilot_prepares_v2_dir_and_passes_deck_solve_pilot_gate(tmp_path):
    v1_rec = json.loads((deck_v2.DEFAULT_V1_DIR / deck_solve.RECORD_FILE).read_text(encoding="utf-8"))

    # Case 1: existing pilot_receipt.json is kept and passes deck_solve.verify_pilot_receipt.
    out1 = tmp_path / "v2_with_receipt"
    _copy_frozen_v2(out1, include_pilot_receipt=True)
    orig_receipt_sha = manifest.file_sha256(out1 / deck_solve.PILOT_RECEIPT_FILE)
    rec, receipt = deck_v2.adopt_pilot(out1, v1_dir=deck_v2.DEFAULT_V1_DIR)

    assert rec["complete"] is False
    assert set(rec["units"]) == {"ref", "d4"}
    assert rec["key"]["runtime"] == v1_rec["key"]["runtime"]
    assert rec["key"]["inputs_sha256"] == v1_rec["key"]["inputs_sha256"]
    assert rec["key"]["freeze_sha256"] == manifest.file_sha256(out1 / deck_solve.FREEZE_FILE)
    assert rec["key"]["plants_sha256"] == manifest.file_sha256(out1 / deck_solve.PLANTS_FILE)
    assert manifest.file_sha256(out1 / "ref.npz") == v1_rec["units"]["ref"]["site_sha256"]
    assert manifest.file_sha256(out1 / "d4.npz") == v1_rec["units"]["d4"]["site_sha256"]
    assert manifest.file_sha256(out1 / deck_solve.PILOT_RECEIPT_FILE) == orig_receipt_sha
    assert receipt["pass"] is True

    # Idempotent re-run succeeds; tampered record.json is refused.
    deck_v2.adopt_pilot(out1, v1_dir=deck_v2.DEFAULT_V1_DIR)
    deck_solve.write_json_atomic({**rec, "complete": True}, out1 / deck_solve.RECORD_FILE)
    with pytest.raises(FileExistsError):
        deck_v2.adopt_pilot(out1, v1_dir=deck_v2.DEFAULT_V1_DIR)

    # Case 2: without pre-existing pilot_receipt.json, adopt_pilot delegates to deck_solve.write_pilot_receipt.
    out2 = tmp_path / "v2_no_receipt"
    _copy_frozen_v2(out2, include_pilot_receipt=False)
    _, receipt2 = deck_v2.adopt_pilot(out2, v1_dir=deck_v2.DEFAULT_V1_DIR)
    assert receipt2["pass"] is True
    assert (out2 / deck_solve.PILOT_RECEIPT_FILE).is_file()


def test_residual_diagnostics_bands_counts_and_unavailable():
    _, _, full_plant, _, _ = deck_solve.load_freeze(STEP_DECK_V2_DIR)
    q = np.asarray(deck_solve.STEP_Q, dtype=np.float64)
    predicted = full_plant.markov(deck_solve.STEP_SLOTS).cumsum(axis=0) * q

    # Exact zero residual -> all correlations unavailable, strict JSON clean.
    zero_diag = deck_v2.residual_diagnostics(predicted, q, full_plant)
    assert zero_diag["computable_M"] == 0
    assert zero_diag["unavailable"]["zero_lag_input"] == 80
    assert zero_diag["total_exceedances"] == 0
    assert zero_diag["vetoes_adequacy"] is False
    json.dumps(zero_diag, allow_nan=False)

    # Non-zero persistent residual -> M=8000, exact Bonferroni bands, exceedances and sign convention verified.
    t = np.arange(deck_solve.STEP_SLOTS, dtype=np.float64)[:, None, None]
    pert = 1e-3 * np.sin(2 * np.pi * t / 40.0) + 5e-3 * (t >= 20)
    diag = deck_v2.residual_diagnostics(predicted + pert, q, full_plant)
    assert diag["computable_M"] == 8000
    assert diag["unavailable"] == {"total": 80, "autocorr": 0, "input_corr": 80, "zero_lag_input": 80}
    alpha_half = 0.01 / (2 * 8000)
    t_crit = float(stats.t.isf(alpha_half, df=518))
    assert math.isclose(diag["input_corr"]["band"], t_crit / math.sqrt(t_crit**2 + 518), rel_tol=1e-12)
    z_crit = float(stats.norm.isf(alpha_half))
    assert math.isclose(diag["autocorr"]["band_range"][0], z_crit / math.sqrt(519), rel_tol=1e-12)
    assert math.isclose(diag["autocorr"]["band_range"][1], z_crit / math.sqrt(470), rel_tol=1e-12)
    assert diag["autocorr"]["exceedances"] > 0
    assert diag["input_corr"]["exceedances"] > 0
    # Positive residual step at t>=20 gives signed correlation matching sign(q[j]) at lag=20.
    for j, q_val in enumerate(q):
        best = diag["input_corr"]["by_direction"][str(j)]["max_abs"]
        assert best["lag"] == 20
        assert (best["r"] > 0) == (q_val > 0)


@pytest.mark.usefixtures("frozen_source", "frozen_numerics")
def test_score_full_deck_writes_receipt_with_train_rmse_and_verdict(tmp_path):
    out = tmp_path / "step-deck-v2-full"
    _copy_frozen_v2(out, include_pilot_receipt=True)
    record, _ = deck_v2.adopt_pilot(out, v1_dir=deck_v2.DEFAULT_V1_DIR)

    # Incomplete record must be refused.
    with pytest.raises(ValueError, match="incomplete"):
        deck_v2.score(out, v1_dir=deck_v2.DEFAULT_V1_DIR)

    plan_doc, _, _, sites, dies, _ = deck_solve.load_plan(out)
    _, _, full_plant, _, _ = deck_solve.load_freeze(out)
    with np.load(out / "ref.npz", allow_pickle=False) as ref_arr:
        ref_temps = ref_arr["temperature_K"].copy()

    preamble_rows = plan_doc["preamble_slots"] * deck_solve.GRID.m
    step_slots = plan_doc["step_slots"]
    total_slots = plan_doc["total_slots"]
    step_pred = full_plant.markov(step_slots).cumsum(axis=0)
    t_idx = np.arange(step_slots, dtype=np.float64)[:, None]

    # Synthesize d0..d3 around the frozen full plant (exact preamble, tiny non-zero residual).
    for j in range(4):
        name = f"d{j}"
        planned = plan_doc["units"][name]
        q_val = planned["q_W"]
        temps = ref_temps.copy()
        delta_slot = step_pred[:, :, j] * q_val + 1e-4 * np.sin(2 * np.pi * t_idx / 30.0)
        temps[preamble_rows:] += np.repeat(delta_slot, deck_solve.GRID.m, axis=0)
        unit_path = out / f"{name}.npz"
        np.savez_compressed(
            unit_path,
            temperature_K=temps,
            time_s=deck_solve.GRID.row_times(total_slots),
            sites=sites,
            dies=np.array(dies),
            slot_sample_rows=preamble_rows + deck_solve.GRID.sample_rows(step_slots),
            preamble_rows=preamble_rows,
            q_W=q_val,
        )
        record["units"][name] = {
            **record["units"]["d4"],
            "direction": j,
            "q_W": q_val,
            "step_map_sha256": planned["step_map_sha256"],
            "load_top_sha256": planned["load_top_sha256"],
            "load_bot_sha256": planned["load_bot_sha256"],
            "site_file": f"{name}.npz",
            "site_sha256": manifest.file_sha256(unit_path),
            "retained_site_bytes": unit_path.stat().st_size,
        }
    record["complete"] = True
    deck_solve.write_json_atomic(record, out / deck_solve.RECORD_FILE)

    receipt = deck_v2.score(out, v1_dir=deck_v2.DEFAULT_V1_DIR)
    assert (out / deck_v2.DECK_RECEIPT_FILE).is_file()
    assert receipt["preamble_exact"] is True
    assert receipt["measured_valid"] is True
    assert receipt["deck_pass"] is True
    assert receipt["control_fails"] is True
    assert receipt["absolute_pass"] is True
    assert receipt["train_rmse_pass"] is True
    assert receipt["cost_ok"] is True
    assert receipt["pass"] is True
    assert receipt["scored"]["directions"] == [0, 1, 2, 3, 4]
    assert receipt["residual_diagnostics"]["computable_M"] == 8000
    assert set(receipt["cost_summary"]["units"]) == set(deck_solve.UNIT_NAMES)
    assert math.isclose(receipt["train_rmse"]["v1_K"], 0.03382990965260504, rel_tol=1e-9)
    assert receipt["train_rmse"]["v2_K"] < 0.1
    assert len(receipt["train_rmse"]["v2_by_program_K"]) == 12
