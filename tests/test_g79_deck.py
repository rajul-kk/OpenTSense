"""G79 step-deck plan, freeze, self-contained pilot veto, and per-unit solve/resume tests (no solver invoked)."""

import json
import subprocess
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from gates.g79.dry import cost, deck, deck_solve, floor, truth
from opentsense import manifest
from opentsense.estimate.dynamic import Plant, PowerPrior
from opentsense.stack import model

SYNTH_POLES = (0.0005, 0.003, 0.012, 0.043)


def _synthetic_basis(n_bins=6, rank=5):
    """Build a well-conditioned buried-only basis with fixed top die and positive P0."""
    rng = np.random.default_rng(79)
    p0 = np.concatenate([np.full(n_bins, 0.05), np.full(n_bins, 0.50)])
    q_mat, _ = np.linalg.qr(rng.normal(size=(n_bins, rank)))
    d_full = np.vstack([np.zeros((n_bins, rank)), q_mat])
    prior = PowerPrior(D=d_full, mu=np.zeros(rank), S=np.eye(rank), phi=0.9)
    return p0, d_full, prior


def _synthetic_plants(n_sites=2, n_dirs=5):
    """Modal full/reduced plants where direction 4 has >=0.1 K response at STEP_Q[4]=0.065 W."""
    a_full = np.exp(-deck_solve.GRID.dt / np.asarray(SYNTH_POLES))
    a_red = a_full[:3]
    rng = np.random.default_rng(79)
    site_scale = rng.uniform(4.0, 6.0, size=(n_sites, n_dirs))
    full_c = np.hstack([w * site_scale for w in (0.2, 0.2, 0.2, 0.4)])
    red_c = np.hstack([w * site_scale for w in (0.2, 0.2, 0.2)])
    full = Plant(
        A=np.diag(np.repeat(a_full, n_dirs)),
        B=np.vstack([(1 - ai) * np.eye(n_dirs) for ai in a_full]),
        C=full_c,
    )
    reduced = Plant(
        A=np.diag(np.repeat(a_red, n_dirs)),
        B=np.vstack([(1 - ai) * np.eye(n_dirs) for ai in a_red]),
        C=red_c,
    )
    return full, reduced


def _checked_read(path, digest):
    data = Path(path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"{path} differs from its pinned SHA-256")
    return data


def _write_synthetic_plan(out, stack, sites, preamble_slots=3, step_slots=2):
    p0, basis_d, prior = _synthetic_basis(n_bins=6, rank=5)
    p0_sha = deck_solve.array_sha256(p0)
    d_sha = deck_solve.array_sha256(basis_d)
    powers, meta = deck.build_loads(
        p0,
        basis_d,
        prior,
        preamble_slots=preamble_slots,
        step_slots=step_slots,
        p0_sha=p0_sha,
        d_sha=d_sha,
    )
    dies = tuple(d.name for d in stack.dies)
    arrays = {
        "P0": np.ascontiguousarray(p0, dtype="<f8"),
        "D": np.ascontiguousarray(basis_d, dtype="<f8"),
        "q": np.ascontiguousarray(deck_solve.STEP_Q, dtype="<f8"),
        "sites": sites,
        "dies": np.array(dies),
    }
    for name, maps in powers.items():
        arrays[f"{name}_top_W"] = np.ascontiguousarray(maps["top"], dtype="<f8")
        arrays[f"{name}_bot_W"] = np.ascontiguousarray(maps["bot"], dtype="<f8")
    out.mkdir(parents=True, exist_ok=True)
    loads_path = out / deck_solve.LOADS_FILE
    np.savez_compressed(loads_path, **arrays)
    stack_rel = cost.STACK.relative_to(cost.ROOT).as_posix()
    doc = {
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "grid_xy": list(stack.grid),
        "dies": list(dies),
        "bins_yx": [2, 3],
        "sites": sites.tolist(),
        "slot_s": deck_solve.GRID.dt,
        "step_s": deck_solve.GRID.step,
        "preamble_slots": preamble_slots,
        "step_slots": step_slots,
        "total_slots": preamble_slots + step_slots,
        "planned_rows": (preamble_slots + step_slots) * deck_solve.GRID.m,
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
    deck_solve.write_json_atomic(doc, out / deck_solve.PLAN_FILE)
    return doc, powers, p0, p0_sha, d_sha


def _write_synthetic_freeze(out, p0_sha, d_sha, n_sites=2):
    full, reduced = _synthetic_plants(n_sites=n_sites)
    sensor_ref = np.full(n_sites, 20.0, dtype=np.float64)
    arrays = {
        "full_A": np.ascontiguousarray(full.A, dtype="<f8"),
        "full_B": np.ascontiguousarray(full.B, dtype="<f8"),
        "full_C": np.ascontiguousarray(full.C, dtype="<f8"),
        "reduced_A": np.ascontiguousarray(reduced.A, dtype="<f8"),
        "reduced_B": np.ascontiguousarray(reduced.B, dtype="<f8"),
        "reduced_C": np.ascontiguousarray(reduced.C, dtype="<f8"),
        "poles_s": np.ascontiguousarray(SYNTH_POLES, dtype="<f8"),
        "sensor_ref": sensor_ref,
    }
    plants_path = out / deck_solve.PLANTS_FILE
    np.savez_compressed(plants_path, **arrays)
    doc = {
        "p0_sha256": p0_sha,
        "d_sha256": d_sha,
        "tau1_s": SYNTH_POLES[-1],
        "tau1_range_s": [SYNTH_POLES[-1], SYNTH_POLES[-1]],
        "poles_s": list(SYNTH_POLES),
        "plants_file": deck_solve.PLANTS_FILE,
        "plants_sha256": manifest.file_sha256(plants_path),
        "full_A_sha256": deck_solve.array_sha256(arrays["full_A"]),
        "full_B_sha256": deck_solve.array_sha256(arrays["full_B"]),
        "full_C_sha256": deck_solve.array_sha256(arrays["full_C"]),
        "reduced_A_sha256": deck_solve.array_sha256(arrays["reduced_A"]),
        "reduced_B_sha256": deck_solve.array_sha256(arrays["reduced_B"]),
        "reduced_C_sha256": deck_solve.array_sha256(arrays["reduced_C"]),
        "sensor_ref_sha256": deck_solve.array_sha256(sensor_ref),
        "train_programs": ["synthetic"],
    }
    deck_solve.write_json_atomic(doc, out / deck_solve.FREEZE_FILE)
    return doc, full, reduced


def _write_synthetic_preamble_baseline(tmp_path, plan_doc, p0, steady_vec):
    """Write a synthetic pinned preamble-v1.json and steady.npy matching plan_doc."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    n_bins = len(p0) // 2
    steady_path = tmp_path / "steady.npy"
    np.save(steady_path, np.asarray(steady_vec, dtype=np.float64)[None, :])
    steady_sha = manifest.file_sha256(steady_path)
    rec = {
        "key": {
            "stack": plan_doc["stack"],
            "ambient_K": plan_doc["ambient_K"],
            "sites": plan_doc["sites"],
            "preamble_slots": {"310ms": plan_doc["preamble_slots"]},
            "train_mean_W_per_bin": {"top": p0[:n_bins].tolist(), "bot": p0[n_bins:].tolist()},
        },
        "runs": {"steady": [{"state": "done", "sites_sha256": steady_sha}]},
        "complete": True,
        "comparison": {
            "handoff_minus_steady_K": [[0.0] * len(steady_vec)],
            "pass": True,
        },
    }
    rec_path = tmp_path / "preamble-v1.json"
    deck_solve.write_json_atomic(rec, rec_path)
    return rec_path, manifest.file_sha256(rec_path), steady_path


def _raw_d4_from_plant(full_plant, ref_temps, q4):
    """Invert floor.slot_truth so deck_score.response(d4_raw, ref_temps, ambient) matches full_plant's step on dir 4."""
    cut = deck_solve.PREAMBLE_SLOTS * deck_solve.GRID.m
    n_rows = ref_temps.shape[0]
    m = deck_solve.GRID.m
    target_r = full_plant.markov(deck_solve.STEP_SLOTS).cumsum(axis=0)[:, :, 4] * q4
    # Build piecewise-constant post-handoff rise whose slot-end lagged trace equals target_r exactly.
    a = np.exp(-deck_solve.GRID.step / floor.SENSOR_TAU_S)
    am = a**m
    raw_delta = np.zeros((n_rows, ref_temps.shape[1]), dtype=np.float64)
    prev_y = np.zeros(ref_temps.shape[1], dtype=np.float64)
    for k in range(deck_solve.STEP_SLOTS):
        # For constant raw_delta=c across the m substeps of slot k: y_end = am * prev_y + (1 - am) * c
        c = (target_r[k] - am * prev_y) / (1.0 - am)
        raw_delta[cut + k * m : cut + (k + 1) * m] = c
        prev_y = target_r[k]
    return ref_temps + raw_delta


def _solve_kwargs(tmp_path, monkeypatch, stack, p0_sha, d_sha, preamble_slots=3, step_slots=2):
    """L45: pass settings as explicit parameters instead of patching deck_solve module constants."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(model, "load", lambda _: stack)
    monkeypatch.setattr(truth, "pinned_solver", lambda _: ("fake", {}))
    peak = tmp_path / "memory.peak"
    peak.write_text("4096", encoding="ascii")

    def fake_read_pinned(path, digest):
        if path == truth.PILOT:
            return json.dumps({"inputs_sha256": {}}).encode("utf-8")
        return _checked_read(path, digest)

    monkeypatch.setattr(truth, "read_pinned", fake_read_pinned)
    return {
        "p0_sha": p0_sha,
        "d_sha": d_sha,
        "preamble_slots": preamble_slots,
        "step_slots": step_slots,
        "solve_code": (),
        "peak_file": peak,
    }


def _stage_ok(rows, grid):
    return {
        "planned_rows": rows,
        "observed_rows_by_die": {"top": rows, "bot": rows},
        "step_s": grid.step,
        "site_reduction_exact": True,
        "scratch_peak_bytes": 1024,
    }


def test_build_loads_checks_hashes_nonnegativity_top_unchanged_and_reconstruction():
    p0, basis_d, prior = _synthetic_basis(n_bins=6, rank=5)
    p0_sha = deck_solve.array_sha256(p0)
    d_sha = deck_solve.array_sha256(basis_d)

    powers, meta = deck.build_loads(
        p0,
        basis_d,
        prior,
        preamble_slots=4,
        step_slots=3,
        p0_sha=p0_sha,
        d_sha=d_sha,
    )
    assert tuple(powers) == deck_solve.UNIT_NAMES
    for name in deck_solve.UNIT_NAMES:
        assert powers[name]["top"].shape == (7, 6)
        assert powers[name]["bot"].shape == (7, 6)
        assert np.all(powers[name]["bot"] >= 0)
        np.testing.assert_array_equal(powers[name]["top"], np.tile(p0[:6], (7, 1)))
        np.testing.assert_array_equal(powers[name]["bot"][:4], np.tile(p0[6:], (4, 1)))
        assert meta[name]["planned_rows"] == 7 * deck_solve.GRID.m

    with pytest.raises(ValueError, match="P0 SHA-256 mismatch"):
        deck.build_loads(p0, basis_d, prior, preamble_slots=4, step_slots=3, p0_sha="0" * 64, d_sha=d_sha)

    with pytest.raises(ValueError, match="D SHA-256 mismatch"):
        deck.build_loads(p0, basis_d, prior, preamble_slots=4, step_slots=3, p0_sha=p0_sha, d_sha="0" * 64)

    tiny_p0 = p0.copy()
    tiny_p0[6:] = 1e-4
    with pytest.raises(ValueError, match="negative or nonfinite bin power"):
        deck.build_loads(
            tiny_p0,
            basis_d,
            prior,
            preamble_slots=4,
            step_slots=3,
            p0_sha=deck_solve.array_sha256(tiny_p0),
            d_sha=d_sha,
        )

    bad_d = basis_d.copy()
    bad_d[0, 0] = 0.1
    with pytest.raises(ValueError, match="top-die power map differs"):
        deck.build_loads(
            p0,
            bad_d,
            prior,
            preamble_slots=4,
            step_slots=3,
            p0_sha=p0_sha,
            d_sha=deck_solve.array_sha256(bad_d),
        )


def test_plan_and_freeze_train_only_never_opens_cal_or_cases_archive(tmp_path, monkeypatch):
    """B1 + freeze stage: train-only I/O, pinned P0/D reproduction, and overwrite refusal."""
    rec = json.loads(deck_solve.TRUTH_V2_RECORD.read_bytes())
    cal_programs = {p for p, u in rec["key"]["planned"].items() if u["split"] == "cal"}
    assert len(cal_programs) == 4
    excluded_names = {"cases.npz", *{f"{p}.npz" for p in cal_programs}}

    real_read_pinned = truth.read_pinned
    real_read_unit = truth.read_unit
    real_np_load = np.load
    verified_units = []

    def guarded_read_pinned(path, digest):
        if Path(path).name in excluded_names:
            raise AssertionError(f"forbidden read of excluded file: {path}")
        return real_read_pinned(path, digest)

    def guarded_read_unit(out_dir, program, planned, unit, sites, dies, prefix=0):
        if program in cal_programs:
            raise AssertionError(f"forbidden truth.read_unit on cal program: {program}")
        verified_units.append(program)
        return real_read_unit(out_dir, program, planned, unit, sites, dies, prefix)

    def guarded_np_load(file, *args, **kwargs):
        if isinstance(file, (str, Path)) and Path(file).name in excluded_names:
            raise AssertionError(f"forbidden np.load on excluded file: {file}")
        return real_np_load(file, *args, **kwargs)

    monkeypatch.setattr(truth, "read_pinned", guarded_read_pinned)
    monkeypatch.setattr(truth, "read_unit", guarded_read_unit)
    monkeypatch.setattr(np, "load", guarded_np_load)

    _, pins, _, _, _, train_plan, _, train_raw = deck.load_train_from_truth_v2()
    assert len(train_plan) == 12
    assert set(verified_units) == set(train_plan) == set(train_raw)
    assert all(p.name not in excluded_names for p in pins)

    # CLI plan + freeze in fresh processes reproduce pinned P0 and D SHA-256 hashes bit-for-bit.
    out = tmp_path / "step-deck"
    deck_py = str(Path(deck.__file__).resolve())
    for stage in ("plan", "freeze"):
        proc = subprocess.run(
            [sys.executable, deck_py, stage, str(out)],
            cwd=cost.ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr

    doc = json.loads((out / deck_solve.PLAN_FILE).read_bytes())
    assert doc["p0_sha256"] == deck_solve.P0_SHA256
    assert doc["d_sha256"] == deck_solve.D_SHA256
    assert "gates/g84/dry/cases.npz" not in doc["inputs_sha256"]
    loaded, _, powers, _, _, _ = deck_solve.load_plan(out)
    assert loaded == doc
    assert set(powers) == set(deck_solve.UNIT_NAMES)

    freeze_doc, _, full, reduced, sensor_ref = deck_solve.load_freeze(out)
    assert freeze_doc["p0_sha256"] == deck_solve.P0_SHA256
    assert freeze_doc["d_sha256"] == deck_solve.D_SHA256
    assert len(freeze_doc["poles_s"]) == 4
    assert "gates/g84/dry/cases.npz" not in freeze_doc["inputs_sha256"]
    assert full.A.shape[0] > reduced.A.shape[0]
    assert sensor_ref.shape == (16,)

    with pytest.raises(FileExistsError):
        deck.plan(out)
    with pytest.raises(FileExistsError):
        deck.freeze(out)


def test_load_plan_rejects_mutant_d4_held_at_p0(tmp_path):
    """B3: load_plan re-derives every unit from P0/D/q and refuses a mutant holding d4 at P0."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    out = tmp_path / "deck"
    doc, _, _, p0_sha, d_sha = _write_synthetic_plan(out, stack, sites, preamble_slots=3, step_slots=2)

    loads_path = out / deck_solve.LOADS_FILE
    with np.load(loads_path, allow_pickle=False) as orig:
        mutated = {k: orig[k] for k in orig.files}
    mutated["d4_bot_W"] = mutated["ref_bot_W"].copy()
    np.savez_compressed(loads_path, **mutated)
    doc["loads_sha256"] = manifest.file_sha256(loads_path)
    doc["units"]["d4"]["load_bot_sha256"] = deck_solve.array_sha256(mutated["d4_bot_W"])
    deck_solve.write_json_atomic(doc, out / deck_solve.PLAN_FILE)

    with pytest.raises(ValueError, match="d4: load array or metadata disagrees with re-derived step deck"):
        deck_solve.load_plan(out, p0_sha=p0_sha, d_sha=d_sha, preamble_slots=3, step_slots=2)


def test_solve_refuses_to_run_before_plants_are_frozen(tmp_path, monkeypatch):
    """Freeze pin: solve refuses even pilot units when freeze.json/plants.npz are missing."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    out = tmp_path / "deck"
    _, _, _, p0_sha, d_sha = _write_synthetic_plan(out, stack, sites)
    kw = _solve_kwargs(tmp_path, monkeypatch, stack, p0_sha, d_sha)

    with pytest.raises(ValueError, match="frozen plants required"):
        deck_solve.solve(out, units="ref,d4", **kw)


def test_pilot_receipt_blocks_flat_d4_bad_preamble_cost_and_flag_tampering(tmp_path, monkeypatch):
    """Self-contained pilot receipt blocks flat d4 (no caller score args), bad preamble, cost breach, and flag flips."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    steady_vec = np.array([320.0, 321.0])
    out = tmp_path / "deck"
    doc, _, p0, p0_sha, d_sha = _write_synthetic_plan(
        out, stack, sites, preamble_slots=deck_solve.PREAMBLE_SLOTS, step_slots=deck_solve.STEP_SLOTS
    )
    _, full_plant, _ = _write_synthetic_freeze(out, p0_sha, d_sha, n_sites=len(sites))
    pre_path, pre_sha, steady_path = _write_synthetic_preamble_baseline(tmp_path, doc, p0, steady_vec)
    kw = _solve_kwargs(
        tmp_path,
        monkeypatch,
        stack,
        p0_sha,
        d_sha,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
    )
    receipt_kw = {
        "p0_sha": p0_sha,
        "d_sha": d_sha,
        "preamble_slots": deck_solve.PREAMBLE_SLOTS,
        "step_slots": deck_solve.STEP_SLOTS,
        "preamble_record_path": pre_path,
        "preamble_record_sha": pre_sha,
        "steady_path": steady_path,
    }

    # Missing or empty pilot receipt blocks full deck (L29).
    with pytest.raises(ValueError, match="pilot receipt required"):
        deck_solve.solve(out, **kw)
    (out / deck_solve.PILOT_RECEIPT_FILE).write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        deck_solve.solve(out, **kw)
    (out / deck_solve.PILOT_RECEIPT_FILE).unlink()

    # Exact-flat d4 pilot (d4 == ref): write_pilot_receipt computes R=0 itself, refused by markov_from_steps.
    def fake_solve_flat(work, st, si, power, bins, slots, grid, exe):
        rows = slots * grid.m
        return np.tile(steady_vec, (rows, 1)), _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve_flat)
    deck_solve.solve(out, units="ref,d4", **kw)
    with pytest.raises(ValueError, match="S\\[0\\] is all zero"):
        deck_solve.write_pilot_receipt(out, **receipt_kw)
    with pytest.raises(ValueError, match="pilot receipt required"):
        deck_solve.solve(out, **kw)

    # Weak/near-flat d4 pilot (signal << 0.1 K): write_pilot_receipt writes a failing receipt and blocks full deck.
    out_weak = tmp_path / "deck-weak"
    doc_w, _, p0_w, p0_sha_w, d_sha_w = _write_synthetic_plan(
        out_weak, stack, sites, preamble_slots=deck_solve.PREAMBLE_SLOTS, step_slots=deck_solve.STEP_SLOTS
    )
    _write_synthetic_freeze(out_weak, p0_sha_w, d_sha_w, n_sites=len(sites))
    pre_path_w, pre_sha_w, steady_path_w = _write_synthetic_preamble_baseline(tmp_path / "bw", doc_w, p0_w, steady_vec)
    kw_w = _solve_kwargs(
        tmp_path / "bw",
        monkeypatch,
        stack,
        p0_sha_w,
        d_sha_w,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
    )

    def fake_solve_weak(work, st, si, power, bins, slots, grid, exe):
        rows = slots * grid.m
        temps = np.tile(steady_vec, (rows, 1))
        if deck_solve.array_sha256(power["bot"]) == doc_w["units"]["d4"]["load_bot_sha256"]:
            temps[deck_solve.PREAMBLE_SLOTS * grid.m :] += 1e-4
        return temps, _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve_weak)
    deck_solve.solve(out_weak, units="ref,d4", **kw_w)
    weak_receipt = deck_solve.write_pilot_receipt(
        out_weak,
        p0_sha=p0_sha_w,
        d_sha=d_sha_w,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
        preamble_record_path=pre_path_w,
        preamble_record_sha=pre_sha_w,
        steady_path=steady_path_w,
    )
    assert weak_receipt["measured_valid"] is False
    assert weak_receipt["deck_pass"] is False
    assert weak_receipt["control_fails"] is False
    assert weak_receipt["verdict"]["proceed"] is False
    assert weak_receipt["pass"] is False
    with pytest.raises(ValueError, match="pilot receipt failed veto"):
        deck_solve.solve(out_weak, **kw_w)

    # Mismatched raw preamble on d4 -> deck_score.response refuses it.
    out_bad = tmp_path / "deck-bad-preamble"
    doc2, _, p0_2, p0_sha2, d_sha2 = _write_synthetic_plan(
        out_bad, stack, sites, preamble_slots=deck_solve.PREAMBLE_SLOTS, step_slots=deck_solve.STEP_SLOTS
    )
    _write_synthetic_freeze(out_bad, p0_sha2, d_sha2, n_sites=len(sites))
    pre_path2, pre_sha2, steady_path2 = _write_synthetic_preamble_baseline(tmp_path / "b2", doc2, p0_2, steady_vec)
    kw2 = _solve_kwargs(
        tmp_path / "b2",
        monkeypatch,
        stack,
        p0_sha2,
        d_sha2,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
    )
    call_idx = [0]

    def fake_solve_bad_preamble(work, st, si, power, bins, slots, grid, exe):
        call_idx[0] += 1
        rows = slots * grid.m
        temps = np.tile(steady_vec, (rows, 1))
        if call_idx[0] == 2:
            temps[0, 0] += 1.0
        return temps, _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve_bad_preamble)
    deck_solve.solve(out_bad, units="ref,d4", **kw2)
    with pytest.raises(ValueError, match="preamble"):
        deck_solve.write_pilot_receipt(
            out_bad,
            p0_sha=p0_sha2,
            d_sha=d_sha2,
            preamble_slots=deck_solve.PREAMBLE_SLOTS,
            step_slots=deck_solve.STEP_SLOTS,
            preamble_record_path=pre_path2,
            preamble_record_sha=pre_sha2,
            steady_path=steady_path2,
        )

    # Genuine passing pilot -> receipt passes; cost breach fails; flipping any single recorded flag fails verify.
    out_good = tmp_path / "deck-good"
    doc3, _, p0_3, p0_sha3, d_sha3 = _write_synthetic_plan(
        out_good, stack, sites, preamble_slots=deck_solve.PREAMBLE_SLOTS, step_slots=deck_solve.STEP_SLOTS
    )
    _write_synthetic_freeze(out_good, p0_sha3, d_sha3, n_sites=len(sites))
    pre_path3, pre_sha3, steady_path3 = _write_synthetic_preamble_baseline(tmp_path / "b3", doc3, p0_3, steady_vec)
    kw3 = _solve_kwargs(
        tmp_path / "b3",
        monkeypatch,
        stack,
        p0_sha3,
        d_sha3,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
    )
    receipt_kw3 = {
        "p0_sha": p0_sha3,
        "d_sha": d_sha3,
        "preamble_slots": deck_solve.PREAMBLE_SLOTS,
        "step_slots": deck_solve.STEP_SLOTS,
        "preamble_record_path": pre_path3,
        "preamble_record_sha": pre_sha3,
        "steady_path": steady_path3,
    }
    n_rows = doc3["planned_rows"]
    ref_arr = np.tile(steady_vec, (n_rows, 1))
    d4_arr = _raw_d4_from_plant(full_plant, ref_arr, doc3["units"]["d4"]["q_W"])

    def fake_solve_good(work, st, si, power, bins, slots, grid, exe):
        bot_sha = deck_solve.array_sha256(power["bot"])
        temps = d4_arr if bot_sha == doc3["units"]["d4"]["load_bot_sha256"] else ref_arr
        return temps, _stage_ok(slots * grid.m, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve_good)
    deck_solve.solve(out_good, units="ref,d4", **kw3)

    # Cost budget breach fails cost_ok and blocks full deck.
    cost_fail = deck_solve.write_pilot_receipt(out_good, max_peak_ram_bytes=1, **receipt_kw3)
    assert cost_fail["cost_ok"] is False
    assert cost_fail["verdict"] == {"proceed": False, "reasons": ["cost"]}
    assert cost_fail["pass"] is False
    with pytest.raises(ValueError, match="pilot receipt failed veto"):
        deck_solve.solve(out_good, **kw3)

    # Passing receipt.
    good_receipt = deck_solve.write_pilot_receipt(out_good, **receipt_kw3)
    assert good_receipt["pass"] is True
    assert good_receipt["verdict"] == {"proceed": True, "reasons": []}
    assert good_receipt["deck_pass"] is True
    assert good_receipt["absolute_pass"] is True
    assert good_receipt["cost_ok"] is True
    assert good_receipt["measured_valid"] is True
    assert good_receipt["control_fails"] is True

    # Flipping any single recorded boolean flag in pilot_receipt.json must fail verify_pilot_receipt.
    receipt_path = out_good / deck_solve.PILOT_RECEIPT_FILE
    for flag in ("deck_pass", "absolute_pass", "cost_ok", "measured_valid", "control_fails", "preamble_exact", "pass"):
        tampered = {**good_receipt, flag: False}
        deck_solve.write_json_atomic(tampered, receipt_path)
        with pytest.raises(ValueError, match="pilot receipt failed veto"):
            deck_solve.solve(out_good, **kw3)
    deck_solve.write_json_atomic(good_receipt, receipt_path)

    # Passing receipt unlocks full deck.
    rec_full = deck_solve.solve(out_good, **kw3)
    assert rec_full["complete"] is True
    assert set(rec_full["units"]) == set(deck_solve.UNIT_NAMES)


def test_solve_pilot_failure_retry_and_input_drift_checkpoint(tmp_path, monkeypatch):
    """S2/L86: normal retry records attempts; input drift checkpoints failure cost durably before cleanup and stops."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    out = tmp_path / "deck"
    doc, _, _, p0_sha, d_sha = _write_synthetic_plan(out, stack, sites)
    _write_synthetic_freeze(out, p0_sha, d_sha, n_sites=len(sites))
    kw = _solve_kwargs(tmp_path, monkeypatch, stack, p0_sha, d_sha)

    ran_hashes = []

    def fake_solve(work, st, si, power, bins, slots, grid, exe):
        bot_sha = deck_solve.array_sha256(power["bot"])
        ran_hashes.append(bot_sha)
        if bot_sha == doc["units"]["d4"]["load_bot_sha256"] and ran_hashes.count(bot_sha) == 1:
            (work / "partial.bin").write_bytes(b"partial-bytes")
            raise RuntimeError("synthetic solver failure on d4")
        rows = slots * grid.m
        return np.full((rows, len(si)), 300.0), _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve)

    with pytest.raises(SystemExit, match="some step-deck units failed"):
        deck_solve.solve(out, units="ref,d4", **kw)
    rec1 = json.loads((out / deck_solve.RECORD_FILE).read_bytes())
    assert rec1["units"]["ref"]["state"] == "done"
    assert rec1["units"]["d4"]["state"] == "failed"
    assert len(rec1["units"]["d4"]["attempts"]) == 1
    assert rec1["units"]["d4"]["attempts"][0]["scratch_bytes_at_failure"] == len(b"partial-bytes")
    assert rec1["units"]["d4"]["attempts"][0]["peak_ram_bytes"] == 4096
    assert "synthetic solver failure" in rec1["units"]["d4"]["attempts"][0]["error"]

    rec2 = deck_solve.solve(out, units="ref,d4", **kw)
    assert rec2["complete"] is False
    assert [a["state"] for a in rec2["units"]["d4"]["attempts"]] == ["failed", "done"]
    assert ran_hashes == [
        doc["units"]["ref"]["load_bot_sha256"],
        doc["units"]["d4"]["load_bot_sha256"],
        doc["units"]["d4"]["load_bot_sha256"],
    ]

    # Input drift during ref solve: must checkpoint failed ref cost durably and stop before d4.
    out_drift = tmp_path / "deck-drift"
    _, _, _, p0_sha_d, d_sha_d = _write_synthetic_plan(out_drift, stack, sites)
    _write_synthetic_freeze(out_drift, p0_sha_d, d_sha_d, n_sites=len(sites))
    kw_drift = _solve_kwargs(tmp_path / "drift-meta", monkeypatch, stack, p0_sha_d, d_sha_d)
    drift_calls = []

    def fake_solve_with_drift(work, st, si, power, bins, slots, grid, exe):
        drift_calls.append(deck_solve.array_sha256(power["bot"]))
        (work / "drift-scratch.bin").write_bytes(b"0123456789abcdef")
        # Mutate pinned freeze.json mid-solve to simulate input drift.
        (out_drift / deck_solve.FREEZE_FILE).write_bytes((out_drift / deck_solve.FREEZE_FILE).read_bytes() + b" ")
        rows = slots * grid.m
        return np.full((rows, len(si)), 300.0), _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve_with_drift)
    with pytest.raises(ValueError, match="changed from its pinned SHA-256"):
        deck_solve.solve(out_drift, units="ref,d4", **kw_drift)
    assert len(drift_calls) == 1  # stopped immediately; d4 never started
    rec_drift = json.loads((out_drift / deck_solve.RECORD_FILE).read_bytes())
    assert rec_drift["units"]["ref"]["state"] == "failed"
    assert "d4" not in rec_drift["units"]
    assert rec_drift["units"]["ref"]["attempts"][0]["scratch_bytes_at_failure"] == 16
    assert rec_drift["units"]["ref"]["attempts"][0]["peak_ram_bytes"] == 4096
    assert "changed from its pinned SHA-256" in rec_drift["units"]["ref"]["attempts"][0]["error"]


def test_solve_pilot_reuse_and_full_deck_completion(tmp_path, monkeypatch):
    """Pilot passes -> receipt unlocks full deck -> ref/d4 reused without re-solving, exact load hashes run."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    steady_vec = np.array([320.0, 321.0])
    out = tmp_path / "deck"
    doc, _, p0, p0_sha, d_sha = _write_synthetic_plan(
        out, stack, sites, preamble_slots=deck_solve.PREAMBLE_SLOTS, step_slots=deck_solve.STEP_SLOTS
    )
    _, full_plant, _ = _write_synthetic_freeze(out, p0_sha, d_sha, n_sites=len(sites))
    pre_path, pre_sha, steady_path = _write_synthetic_preamble_baseline(tmp_path, doc, p0, steady_vec)
    kw = _solve_kwargs(
        tmp_path,
        monkeypatch,
        stack,
        p0_sha,
        d_sha,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
    )

    n_rows = doc["planned_rows"]
    ref_arr = np.tile(steady_vec, (n_rows, 1))
    d4_arr = _raw_d4_from_plant(full_plant, ref_arr, doc["units"]["d4"]["q_W"])
    ran_hashes = []

    def fake_solve(work, st, si, power, bins, slots, grid, exe):
        bot_sha = deck_solve.array_sha256(power["bot"])
        ran_hashes.append(bot_sha)
        temps = d4_arr if bot_sha == doc["units"]["d4"]["load_bot_sha256"] else ref_arr
        return temps, _stage_ok(slots * grid.m, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve)

    deck_solve.solve(out, units="ref,d4", **kw)
    receipt = deck_solve.write_pilot_receipt(
        out,
        p0_sha=p0_sha,
        d_sha=d_sha,
        preamble_slots=deck_solve.PREAMBLE_SLOTS,
        step_slots=deck_solve.STEP_SLOTS,
        preamble_record_path=pre_path,
        preamble_record_sha=pre_sha,
        steady_path=steady_path,
    )
    assert receipt["pass"] is True

    rec = deck_solve.solve(out, **kw)
    assert rec["complete"] is True
    assert set(rec["units"]) == set(deck_solve.UNIT_NAMES)
    expected_order = ["ref", "d4", "d0", "d1", "d2", "d3"]
    assert ran_hashes == [doc["units"][n]["load_bot_sha256"] for n in expected_order]

    # Re-running completed deck does zero solves.
    deck_solve.solve(out, **kw)
    assert len(ran_hashes) == 6


def test_solve_detects_tampered_retained_unit(tmp_path, monkeypatch):
    """Tampering with any retained unit archive is refused on resume."""
    stack = replace(model.load(cost.STACK), grid=(6, 4))
    sites = np.array([[0, 0, 0], [1, 1, 1]])
    out = tmp_path / "deck"
    _, _, _, p0_sha, d_sha = _write_synthetic_plan(out, stack, sites)
    _write_synthetic_freeze(out, p0_sha, d_sha, n_sites=len(sites))
    kw = _solve_kwargs(tmp_path, monkeypatch, stack, p0_sha, d_sha)

    def fake_solve(work, st, si, power, bins, slots, grid, exe):
        rows = slots * grid.m
        return np.full((rows, len(si)), 300.0), _stage_ok(rows, grid)

    monkeypatch.setattr(cost, "run_resolution", fake_solve)
    deck_solve.solve(out, units="ref,d4", **kw)
    ref_file = out / "ref.npz"
    ref_file.write_bytes(ref_file.read_bytes() + b"corrupt")
    with pytest.raises(ValueError, match="pinned SHA-256"):
        deck_solve.solve(out, units="ref,d4", **kw)
