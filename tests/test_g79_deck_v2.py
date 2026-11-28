"""Unit tests for G79 Amendment 2 re-freeze and pilot re-scoring (`deck_v2.py` + `deck_score.py`)."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.g79.dry import (
    deck,
    deck_score,
    deck_solve,
    deck_v2,
    floor,
    preamble_pilot,
    stim_solve,
)
from opentsense import manifest


def test_v1_freeze_reproduces_bit_identically_through_updated_freeze_plants():
    """A15: default `extra_readout_traces=None` must reproduce step-deck-v1 plants bit-identically."""
    v1_dir = stim_solve.STEP_DECK_V1_DIR
    v1_doc, _, v1_full, v1_red, v1_sref = deck_solve.load_freeze(v1_dir)

    _, _, stack, _, _, train_plan, train_workloads, train_raw = deck.load_train_from_truth_v2()
    dies = tuple(d.name for d in stack.dies)
    mean = preamble_pilot.train_mean(train_plan, train_workloads)
    p0 = np.concatenate([mean[d] for d in dies])
    p_train = np.vstack([np.column_stack([train_workloads[p][0][d] for d in dies]) for p in train_plan])
    n_bins = p_train.shape[1] // 2
    prior = floor.incremental_prior(p_train, p0, np.kron(np.eye(2), np.ones((1, n_bins))))
    traces, sensor_ref = deck_score.train_traces(
        train_plan, train_workloads, train_raw, stack.ambient_K, p0, prior, prefix=deck_solve.PREAMBLE_SLOTS
    )

    frozen = deck_score.freeze_plants(traces, train_raw, stack.ambient_K, prefix=deck_solve.PREAMBLE_SLOTS)
    assert frozen["tau1_s"] == v1_doc["tau1_s"]
    assert frozen["poles_s"] == v1_doc["poles_s"]
    assert np.array_equal(sensor_ref, v1_sref)
    assert np.array_equal(frozen["full"].A, v1_full.A)
    assert np.array_equal(frozen["full"].B, v1_full.B)
    assert np.array_equal(frozen["full"].C, v1_full.C)
    assert np.array_equal(frozen["reduced"].A, v1_red.A)
    assert np.array_equal(frozen["reduced"].B, v1_red.B)
    assert np.array_equal(frozen["reduced"].C, v1_red.C)


def test_stimulus_traces_reach_readout_only_and_preserve_v1_invariants(tmp_path):
    """P0, D, tau1, poles, A, B, and sensor_ref are unchanged by stimulus traces; only C changes."""
    v1_dir = stim_solve.STEP_DECK_V1_DIR
    v1_doc, _, _, _, _ = deck_solve.load_freeze(v1_dir)
    out = tmp_path / "step-deck-v2"

    doc = deck_v2.freeze(out, stim_dir=deck_v2.DEFAULT_STIM_DIR, v1_dir=v1_dir)
    assert doc["p0_sha256"] == v1_doc["p0_sha256"]
    assert doc["d_sha256"] == v1_doc["d_sha256"]
    assert doc["tau1_s"] == v1_doc["tau1_s"]
    assert doc["poles_s"] == v1_doc["poles_s"]
    assert doc["sensor_ref_sha256"] == v1_doc["sensor_ref_sha256"]
    assert doc["full_A_sha256"] == v1_doc["full_A_sha256"]
    assert doc["full_B_sha256"] == v1_doc["full_B_sha256"]
    assert doc["reduced_A_sha256"] == v1_doc["reduced_A_sha256"]
    assert doc["reduced_B_sha256"] == v1_doc["reduced_B_sha256"]
    # Stimulus traces actually entered the readout fit.
    assert doc["full_C_sha256"] != v1_doc["full_C_sha256"]
    assert doc["reduced_C_sha256"] != v1_doc["reduced_C_sha256"]
    # Plan and loads hash-equal v1.
    assert manifest.file_sha256(out / deck_solve.PLAN_FILE) == manifest.file_sha256(v1_dir / deck_solve.PLAN_FILE)
    assert manifest.file_sha256(out / deck_solve.LOADS_FILE) == manifest.file_sha256(v1_dir / deck_solve.LOADS_FILE)
    # LOO structure covers all 12 real programs and 6 stimulus units.
    assert len(doc["loo"]["real_programs"]) == 12
    assert len(doc["loo"]["stimulus_units_reported"]) == 6
    assert len(doc["loo"]["real_max_gain_change"]) == 5


def test_freeze_refuses_existing_out_dir(tmp_path):
    existing = tmp_path / "step-deck-v2"
    existing.mkdir()
    with pytest.raises(FileExistsError):
        deck_v2.freeze(existing, stim_dir=deck_v2.DEFAULT_STIM_DIR, v1_dir=deck_v2.DEFAULT_V1_DIR)


def test_freeze_refuses_incomplete_stim_record_or_mismatched_stimulus_hash(tmp_path):
    # Copy only stim-v1/record.json into two temp dirs and tamper complete / stimulus_sha256.
    src_rec = json.loads((deck_v2.DEFAULT_STIM_DIR / stim_solve.RECORD_FILE).read_text(encoding="utf-8"))

    # Case 1: complete=False
    bad_inc = tmp_path / "stim-incomplete"
    bad_inc.mkdir()
    rec_inc = {**src_rec, "complete": False}
    deck_solve.write_json_atomic(rec_inc, bad_inc / stim_solve.RECORD_FILE)
    with pytest.raises(ValueError, match="not complete"):
        deck_v2.freeze(tmp_path / "out_inc", stim_dir=bad_inc, v1_dir=deck_v2.DEFAULT_V1_DIR, rebuild_plan=False)
    assert not (tmp_path / "out_inc").exists()

    # Case 2: stimulus_sha256 mismatch on s100
    bad_hash = tmp_path / "stim-badhash"
    bad_hash.mkdir()
    rec_hash = json.loads(json.dumps(src_rec))
    rec_hash["units"]["s100"]["stimulus_sha256"] = "0" * 64
    deck_solve.write_json_atomic(rec_hash, bad_hash / stim_solve.RECORD_FILE)
    with pytest.raises(ValueError, match="stimulus_sha256"):
        deck_v2.freeze(tmp_path / "out_hash", stim_dir=bad_hash, v1_dir=deck_v2.DEFAULT_V1_DIR, rebuild_plan=False)
    assert not (tmp_path / "out_hash").exists()


def test_pilot_receipt_reuses_v1_units_without_new_solves(tmp_path):
    out = tmp_path / "step-deck-v2"
    deck_v2.freeze(out, stim_dir=deck_v2.DEFAULT_STIM_DIR, v1_dir=deck_v2.DEFAULT_V1_DIR, rebuild_plan=False)
    receipt = deck_v2.write_pilot_receipt(out, v1_dir=deck_v2.DEFAULT_V1_DIR)

    v1_receipt = json.loads((deck_v2.DEFAULT_V1_DIR / deck_solve.PILOT_RECEIPT_FILE).read_text(encoding="utf-8"))
    assert receipt["ref_site_sha256"] == v1_receipt["ref_site_sha256"]
    assert receipt["d4_site_sha256"] == v1_receipt["d4_site_sha256"]
    assert receipt["plan_sha256"] == v1_receipt["plan_sha256"]
    assert receipt["freeze_sha256"] != v1_receipt["freeze_sha256"]
    assert receipt["preamble_exact"] is True
    assert receipt["measured_valid"] is True
    assert receipt["absolute_pass"] is True
    assert receipt["cost_ok"] is True
    assert not (out / "ref.npz").exists()
    assert not (out / "d4.npz").exists()
    assert (out / deck_solve.PILOT_RECEIPT_FILE).is_file()
