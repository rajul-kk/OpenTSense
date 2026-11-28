"""G79 Amendment 2 stage CLI: re-freeze plants with stimulus units into step-deck-v2 and re-score the pilot.

- `freeze <out> --stim-dir gates/g79/runs/stim-v1`: verifies that rebuilding the step-deck plan
  reproduces v1's plan.json and loads.npz byte-for-byte, authenticates the completed stimulus batch
  against `excite-probe-v3.json` (`designs[3]`), adds stimulus traces ONLY to the full and reduced
  plant readout fits (leaving P0, D, tau1, poles, and sensor_ref on the 12 real train programs),
  runs real-program and stimulus-unit leave-one-out gain checks, and writes a new versioned dir.
- `pilot-receipt <out>`: re-scores v1's measured ref and d4 units (reused by SHA-256 from
  `runs/step-deck-v1`, no new solves) against the v2 freeze using the same receipt rule and limits.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import platform
import shutil
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import (
    cost,
    deck,
    deck_score,
    deck_solve,
    direct_probe,
    excite_probe,
    floor,
    preamble_pilot,
    stim_solve,
    truth,
)
from opentsense import manifest
from opentsense.estimate.trace import sample_temperature

GRID = deck_solve.GRID
PREAMBLE_SLOTS = deck_solve.PREAMBLE_SLOTS
STIM_SLOTS = stim_solve.STIM_SLOTS
DEFAULT_STIM_DIR = cost.ROOT / "gates/g79/runs/stim-v1"
DEFAULT_V1_DIR = stim_solve.STEP_DECK_V1_DIR


def load_stimulus_traces(
    stim_dir,
    *,
    stack,
    sites,
    dies,
    p0,
    basis_d,
    prior,
    sensor_ref,
    probe_path=stim_solve.PROBE_RECORD,
    probe_sha=stim_solve.PROBE_SHA256,
    p0_sha=None,
    d_sha=None,
    preamble_slots=PREAMBLE_SLOTS,
    stim_slots=STIM_SLOTS,
    dwell_slots=stim_solve.DWELL_SLOTS,
):
    """Authenticate a completed stimulus batch and build (u, y) readout traces about the train sensor_ref."""
    stim_dir = Path(stim_dir)
    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha
    _, design_row, probe_digest = stim_solve.load_probe_spec(
        probe_path,
        probe_sha=probe_sha,
        stim_slots=stim_slots,
        dwell_slots=dwell_slots,
    )

    record_path = stim_dir / stim_solve.RECORD_FILE
    if not record_path.is_file():
        raise FileNotFoundError(f"missing stimulus record: {record_path}")
    record_bytes = record_path.read_bytes()
    record_sha = sha256(record_bytes).hexdigest()
    record = json.loads(record_bytes)

    if record.get("complete") is not True:
        raise ValueError(f"{record_path}: stimulus batch is not complete (complete={record.get('complete')!r})")

    key = record.get("key", {})
    units = record.get("units", {})
    planned = key.get("planned", {})
    if (
        key.get("probe_sha256") != probe_digest
        or key.get("p0_sha256") != expected_p0
        or key.get("d_sha256") != expected_d
        or key.get("stack") != stack.name
        or key.get("ambient_K") != stack.ambient_K
        or key.get("sites") != sites.tolist()
        or tuple(key.get("dies", ())) != tuple(dies)
        or key.get("slot_s") != GRID.dt
        or key.get("step_s") != GRID.step
        or key.get("preamble_slots") != preamble_slots
        or key.get("stim_slots") != stim_slots
        or set(units) != set(stim_solve.UNIT_NAMES)
        or set(planned) != set(stim_solve.UNIT_NAMES)
    ):
        raise ValueError(f"{record_path}: stimulus record metadata disagrees with pinned probe, stack, or basis")

    n_bins = len(p0) // 2
    p_top = p0[:n_bins]
    p_bot = p0[n_bins:]
    d_bot = basis_d[n_bins:]

    stim_traces = {}
    stim_pins = {record_path: record_sha, Path(probe_path): probe_digest}
    for idx, name in enumerate(stim_solve.UNIT_NAMES):
        exp_stim_sha = design_row["stimulus_sha256"][idx]
        if (
            planned[name].get("stimulus_sha256") != exp_stim_sha
            or units[name].get("stimulus_sha256") != exp_stim_sha
            or units[name].get("state") != "done"
        ):
            raise ValueError(f"{name}: stimulus_sha256 or completion state disagrees with probe designs[3]")

        temps = stim_solve.verify_unit_output(stim_dir, name, planned[name], units[name], sites, dies, stack.ambient_K)
        unit_path = stim_dir / units[name]["site_file"]
        stim_pins[unit_path] = units[name]["site_sha256"]
        with np.load(BytesIO(truth.read_pinned(unit_path, units[name]["site_sha256"])), allow_pickle=False) as arr:
            stim_u = np.asarray(arr["stimulus_u"], dtype=np.float64)
        if deck_solve.array_sha256(stim_u) != exp_stim_sha:
            raise ValueError(f"{name}: stimulus_u array SHA-256 differs from probe designs[3]")

        # Cross-check coefficient reconstruction against the pinned prior basis.
        power_stim = np.hstack([np.repeat(p_top[None, :], stim_slots, axis=0), p_bot[None, :] + stim_u @ d_bot.T])
        if not np.allclose(prior.coefficients(power_stim - p0), stim_u, rtol=0, atol=1e-12):
            raise ValueError(f"{name}: stimulus_u disagrees with prior.coefficients reconstruction")

        _, post_lagged = floor.workload_signal(temps - stack.ambient_K, stim_slots, preamble_slots)
        y = sample_temperature(post_lagged - sensor_ref, GRID, stim_slots, 0, None)
        stim_traces[name] = (stim_u, y)

    return stim_traces, stim_pins, record_sha, probe_digest


def loo_gain_analysis(real_traces, stim_traces, full_plant, poles):
    """Leave-one-out DC gain vector change per direction: real programs (with all stim) and stim units (reported)."""
    progs = sorted(real_traces)
    stim_names = tuple(stim_traces)
    m = real_traces[progs[0]][0].shape[1]
    g_full = excite_probe.dc_gain(full_plant.C, m)
    g_norms = [float(np.linalg.norm(g_full[:, j])) for j in range(m)]
    stim_list = [stim_traces[s] for s in stim_names]

    real_loo = {}
    for p in progs:
        fit_list = [real_traces[q] for q in progs if q != p] + stim_list
        g_p = excite_probe.dc_gain(direct_probe.fit_plant(fit_list, poles, GRID.dt).C, m)
        real_loo[p] = [float(np.linalg.norm(g_p[:, j] - g_full[:, j]) / g_norms[j]) for j in range(m)]

    real_list = [real_traces[p] for p in progs]
    stim_loo = {}
    for s in stim_names:
        fit_list = real_list + [stim_traces[k] for k in stim_names if k != s]
        g_s = excite_probe.dc_gain(direct_probe.fit_plant(fit_list, poles, GRID.dt).C, m)
        stim_loo[s] = [float(np.linalg.norm(g_s[:, j] - g_full[:, j]) / g_norms[j]) for j in range(m)]

    return {
        "dc_gain_norm_K_per_W": g_norms,
        "real_programs": real_loo,
        "real_max_gain_change": np.max(list(real_loo.values()), axis=0).tolist(),
        "stimulus_units_reported": stim_loo,
        "stimulus_max_gain_change": np.max(list(stim_loo.values()), axis=0).tolist() if stim_loo else [],
    }


def _verify_and_stage_v1_plan(
    out,
    v1_dir,
    *,
    truth_record_path=None,
    truth_record_sha=None,
    truth_dir=None,
    p0_sha=None,
    d_sha=None,
    rebuild_plan=True,
):
    """Require rebuilt plan.json and loads.npz to hash-equal v1's, then copy verified files into `out`."""
    v1_dir = Path(v1_dir)
    v1_plan_doc, v1_plan_sha, _, _, _, _ = deck_solve.load_plan(v1_dir, p0_sha=p0_sha, d_sha=d_sha)
    v1_loads_sha = v1_plan_doc["loads_sha256"]

    if rebuild_plan:
        with TemporaryDirectory(prefix=".replan-check-", dir=out.parent) as tmp:
            rebuilt = Path(tmp) / "rebuilt"
            deck.plan(
                rebuilt,
                truth_record_path=truth_record_path,
                truth_record_sha=truth_record_sha,
                truth_dir=truth_dir,
            )
            rebuilt_plan_sha = manifest.file_sha256(rebuilt / deck_solve.PLAN_FILE)
            rebuilt_loads_sha = manifest.file_sha256(rebuilt / deck_solve.LOADS_FILE)
            if rebuilt_loads_sha != v1_loads_sha:
                raise ValueError(
                    f"rebuilt loads.npz SHA-256 {rebuilt_loads_sha} != v1 {v1_loads_sha}; stopping re-pilot"
                )
            if rebuilt_plan_sha != v1_plan_sha:
                raise ValueError(
                    f"rebuilt plan.json SHA-256 {rebuilt_plan_sha} != v1 {v1_plan_sha}; stopping re-pilot"
                )

    out.mkdir(parents=True, exist_ok=False)
    for name, expected_sha in ((deck_solve.PLAN_FILE, v1_plan_sha), (deck_solve.LOADS_FILE, v1_loads_sha)):
        shutil.copyfile(v1_dir / name, out / name)
        if manifest.file_sha256(out / name) != expected_sha:
            raise ValueError(f"copied {name} SHA-256 disagrees with v1")
    return v1_plan_doc, v1_plan_sha, v1_loads_sha


def freeze(
    out,
    *,
    stim_dir=DEFAULT_STIM_DIR,
    v1_dir=DEFAULT_V1_DIR,
    truth_record_path=None,
    truth_record_sha=None,
    truth_dir=None,
    probe_path=stim_solve.PROBE_RECORD,
    probe_sha=stim_solve.PROBE_SHA256,
    p0_sha=None,
    d_sha=None,
    rebuild_plan=True,
):
    """Freeze step-deck-v2 plants with stimulus units in the readout fit only; refuse if `out` exists."""
    start = perf_counter()
    out = Path(out)
    stim_dir = Path(stim_dir)
    v1_dir = Path(v1_dir)
    if out.exists():
        raise FileExistsError(f"output directory already exists (records are never overwritten): {out}")

    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha

    rec, pins, stack, sites, _, train_plan, train_workloads, train_raw = deck.load_train_from_truth_v2(
        truth_record_path=truth_record_path,
        truth_record_sha=truth_record_sha,
        truth_dir=truth_dir,
    )
    dies = tuple(d.name for d in stack.dies)
    mean = preamble_pilot.train_mean(train_plan, train_workloads)
    if rec["key"]["train_mean_W_per_bin"] != {d: v.tolist() for d, v in mean.items()}:
        raise ValueError("recomputed train mean disagrees with truth-v2 record")

    p0 = np.concatenate([mean[d] for d in dies])
    p_train = np.vstack([np.column_stack([train_workloads[p][0][d] for d in dies]) for p in train_plan])
    n_bins = p_train.shape[1] // 2
    rail_rows = np.kron(np.eye(2), np.ones((1, n_bins)))
    prior = floor.incremental_prior(p_train, p0, rail_rows)
    basis_d = prior.D
    if deck_solve.array_sha256(p0) != expected_p0:
        raise ValueError(f"P0 SHA-256 mismatch: got {deck_solve.array_sha256(p0)}, expected {expected_p0}")
    if deck_solve.array_sha256(basis_d) != expected_d:
        raise ValueError(f"D SHA-256 mismatch: got {deck_solve.array_sha256(basis_d)}, expected {expected_d}")

    traces, sensor_ref = deck_score.train_traces(
        train_plan, train_workloads, train_raw, stack.ambient_K, p0, prior, prefix=PREAMBLE_SLOTS
    )
    stim_traces, stim_pins, stim_record_sha, probe_digest = load_stimulus_traces(
        stim_dir,
        stack=stack,
        sites=sites,
        dies=dies,
        p0=p0,
        basis_d=basis_d,
        prior=prior,
        sensor_ref=sensor_ref,
        probe_path=probe_path,
        probe_sha=probe_sha,
        p0_sha=expected_p0,
        d_sha=expected_d,
    )

    stim_list = [stim_traces[name] for name in stim_solve.UNIT_NAMES]
    frozen = deck_score.freeze_plants(
        traces,
        train_raw,
        stack.ambient_K,
        prefix=PREAMBLE_SLOTS,
        extra_readout_traces=stim_list,
    )
    full = frozen["full"]
    reduced = frozen["reduced"]
    poles = tuple(frozen["poles_s"])
    poles_arr = np.ascontiguousarray(poles, dtype="<f8")
    sensor_ref_arr = np.ascontiguousarray(sensor_ref, dtype="<f8")

    # Verify v1 invariants (tau1, poles, A, B, sensor_ref must stay bit-identical to v1).
    v1_freeze_path = v1_dir / deck_solve.FREEZE_FILE
    if v1_freeze_path.is_file():
        v1_freeze_doc, _, _, _, _ = deck_solve.load_freeze(v1_dir, p0_sha=expected_p0, d_sha=expected_d)
        for key_name, arr in (
            ("full_A", full.A),
            ("full_B", full.B),
            ("reduced_A", reduced.A),
            ("reduced_B", reduced.B),
            ("sensor_ref", sensor_ref_arr),
        ):
            if deck_solve.array_sha256(arr) != v1_freeze_doc[f"{key_name}_sha256"]:
                raise ValueError(f"v2 {key_name} drifted from v1 freeze; stimulus traces must affect readout only")
        if v1_freeze_doc["poles_s"] != list(poles) or v1_freeze_doc["tau1_s"] != float(frozen["tau1_s"]):
            raise ValueError("v2 tau1 or poles drifted from v1 freeze")

    loo = loo_gain_analysis(traces, stim_traces, full, poles)

    code_paths = (
        Path(__file__).resolve(),
        Path(deck.__file__).resolve(),
        Path(deck_solve.__file__).resolve(),
        Path(deck_score.__file__).resolve(),
        Path(direct_probe.__file__).resolve(),
        Path(excite_probe.__file__).resolve(),
        Path(stim_solve.__file__).resolve(),
        Path(floor.__file__).resolve(),
        cost.ROOT / "opentsense/estimate/dynamic.py",
    )
    pins.update(stim_pins)
    pins.update({p: manifest.file_sha256(p) for p in code_paths})
    truth.check_inputs(pins)

    # Verify rebuilt plan.json and loads.npz hash-equal v1 before creating `out`.
    _, v1_plan_sha, v1_loads_sha = _verify_and_stage_v1_plan(
        out,
        v1_dir,
        truth_record_path=truth_record_path,
        truth_record_sha=truth_record_sha,
        truth_dir=truth_dir,
        p0_sha=expected_p0,
        d_sha=expected_d,
        rebuild_plan=rebuild_plan,
    )

    arrays = {
        "full_A": np.ascontiguousarray(full.A, dtype="<f8"),
        "full_B": np.ascontiguousarray(full.B, dtype="<f8"),
        "full_C": np.ascontiguousarray(full.C, dtype="<f8"),
        "reduced_A": np.ascontiguousarray(reduced.A, dtype="<f8"),
        "reduced_B": np.ascontiguousarray(reduced.B, dtype="<f8"),
        "reduced_C": np.ascontiguousarray(reduced.C, dtype="<f8"),
        "poles_s": poles_arr,
        "sensor_ref": sensor_ref_arr,
    }
    plants_path = out / deck_solve.PLANTS_FILE
    with TemporaryDirectory(prefix=".freeze-", dir=out) as scratch:
        staged = Path(scratch) / deck_solve.PLANTS_FILE
        np.savez_compressed(staged, **arrays)
        plants_sha = manifest.file_sha256(staged)
        staged.replace(plants_path)

    solver_pins = {k: v for k, v in rec["key"]["inputs_sha256"].items() if k.startswith("/opt/3d-ice/")}
    inputs_map = {**solver_pins}
    for p, h in pins.items():
        rp = Path(p).resolve()
        inputs_map[rp.relative_to(cost.ROOT).as_posix() if rp.is_relative_to(cost.ROOT) else rp.as_posix()] = h

    doc = {
        "amendment": "Amendment 2",
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "sites": sites.tolist(),
        "preamble_slots": PREAMBLE_SLOTS,
        "plan_sha256": v1_plan_sha,
        "loads_sha256": v1_loads_sha,
        "p0_sha256": deck_solve.array_sha256(p0),
        "d_sha256": deck_solve.array_sha256(basis_d),
        "tau1_s": float(frozen["tau1_s"]),
        "tau1_range_s": [float(v) for v in frozen["tau1_range_s"]],
        "poles_s": [float(v) for v in poles],
        "plants_file": deck_solve.PLANTS_FILE,
        "plants_sha256": plants_sha,
        "full_A_sha256": deck_solve.array_sha256(arrays["full_A"]),
        "full_B_sha256": deck_solve.array_sha256(arrays["full_B"]),
        "full_C_sha256": deck_solve.array_sha256(arrays["full_C"]),
        "reduced_A_sha256": deck_solve.array_sha256(arrays["reduced_A"]),
        "reduced_B_sha256": deck_solve.array_sha256(arrays["reduced_B"]),
        "reduced_C_sha256": deck_solve.array_sha256(arrays["reduced_C"]),
        "sensor_ref_sha256": deck_solve.array_sha256(arrays["sensor_ref"]),
        "train_programs": sorted(train_plan),
        "stimulus_dir": stim_dir.resolve().relative_to(cost.ROOT).as_posix()
        if stim_dir.resolve().is_relative_to(cost.ROOT)
        else stim_dir.as_posix(),
        "stimulus_record_sha256": stim_record_sha,
        "probe_sha256": probe_digest,
        "stimulus_units": list(stim_solve.UNIT_NAMES),
        "loo": loo,
        "wall_s": perf_counter() - start,
        "inputs_sha256": inputs_map,
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "platform": platform.machine(),
            "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
        },
    }
    deck_solve.write_json_atomic(doc, out / deck_solve.FREEZE_FILE)
    return doc


def write_pilot_receipt(
    out,
    *,
    v1_dir=DEFAULT_V1_DIR,
    p0_sha=None,
    d_sha=None,
    preamble_slots=None,
    step_slots=None,
    preamble_record_path=None,
    preamble_record_sha=None,
    steady_path=None,
    max_unit_wall_s=deck_solve.MAX_UNIT_WALL_S,
    max_peak_ram_bytes=deck_solve.MAX_CONTAINER_PEAK_RAM_BYTES,
    max_unit_scratch_bytes=deck_solve.MAX_UNIT_SCRATCH_BYTES,
):
    """Re-score v1's measured ref and d4 units (by SHA-256, no new solves) against the v2 freeze."""
    start = perf_counter()
    out = Path(out)
    v1_dir = Path(v1_dir)
    plan_doc, plan_sha, _, sites, dies, _ = deck_solve.load_plan(
        out, p0_sha=p0_sha, d_sha=d_sha, preamble_slots=preamble_slots, step_slots=step_slots
    )
    v1_plan_doc, v1_plan_sha, _, _, _, _ = deck_solve.load_plan(
        v1_dir, p0_sha=p0_sha, d_sha=d_sha, preamble_slots=preamble_slots, step_slots=step_slots
    )
    if plan_sha != v1_plan_sha or plan_doc["loads_sha256"] != v1_plan_doc["loads_sha256"]:
        raise ValueError("v2 plan.json or loads.npz differs from v1; refusing to reuse v1 pilot solves")

    freeze_doc, freeze_sha, full_plant, reduced_plant, _ = deck_solve.load_freeze(out, p0_sha=p0_sha, d_sha=d_sha)
    v1_record_path = v1_dir / deck_solve.RECORD_FILE
    v1_record_bytes = v1_record_path.read_bytes()
    v1_record_sha = sha256(v1_record_bytes).hexdigest()
    v1_record = json.loads(v1_record_bytes)
    rec_key = v1_record.get("key", {})
    if rec_key.get("plan_sha256") != v1_plan_sha or rec_key.get("loads_sha256") != v1_plan_doc["loads_sha256"]:
        raise ValueError("v1 record.json key does not match pinned plan.json and loads.npz")

    units_rec = v1_record.get("units", {})
    for name in deck_solve.PILOT_UNITS:
        if name not in units_rec or units_rec[name].get("state") != "done":
            raise ValueError(f"v1 pilot unit {name!r} is not completed")

    ref_temps = deck_solve.verify_unit_output(v1_dir, "ref", plan_doc["units"]["ref"], units_rec["ref"], sites, dies)
    d4_temps = deck_solve.verify_unit_output(v1_dir, "d4", plan_doc["units"]["d4"], units_rec["d4"], sites, dies)
    preamble_rows = plan_doc["preamble_slots"] * GRID.m
    if preamble_rows <= 0 or ref_temps.size == 0 or d4_temps.size == 0:
        raise ValueError("pilot preamble rows and site arrays must be non-empty")

    preamble_exact = bool(np.array_equal(d4_temps[:preamble_rows], ref_temps[:preamble_rows]))
    response_r = deck_score.response(d4_temps, ref_temps, plan_doc["ambient_K"])
    q4 = plan_doc["units"]["d4"]["q_W"]
    scored = deck_score.score(response_r[:, :, None], [q4], (4,), full_plant, reduced_plant)

    steady, handoff, preamble_sha, steady_sha = deck_solve._load_preamble_baseline(
        plan_doc,
        sites,
        preamble_record_path=preamble_record_path,
        preamble_record_sha=preamble_record_sha,
        steady_path=steady_path,
    )
    absolute = deck_score.absolute_check(ref_temps, steady, handoff)
    cost_ok, cost_summary = deck_solve._pilot_cost_summary(
        v1_record,
        units_rec,
        max_unit_wall_s=max_unit_wall_s,
        max_peak_ram_bytes=max_peak_ram_bytes,
        max_unit_scratch_bytes=max_unit_scratch_bytes,
    )
    verdict = deck_score.pilot_verdict(scored, absolute, cost_ok)
    measured_valid = bool(scored["measured_valid"])
    control_fails = bool(scored["control_fails"])
    deck_pass = bool(scored["deck_pass"])
    absolute_pass = bool(absolute["pass"])

    receipt = {
        "plan_sha256": plan_sha,
        "freeze_sha256": freeze_sha,
        "plants_sha256": freeze_doc["plants_sha256"],
        "reused_pilot_dir": v1_dir.resolve().relative_to(cost.ROOT).as_posix()
        if v1_dir.resolve().is_relative_to(cost.ROOT)
        else v1_dir.as_posix(),
        "reused_record_sha256": v1_record_sha,
        "ref_site_sha256": units_rec["ref"]["site_sha256"],
        "d4_site_sha256": units_rec["d4"]["site_sha256"],
        "preamble_record_sha256": preamble_sha,
        "steady_sha256": steady_sha,
        "preamble_rows": preamble_rows,
        "preamble_exact": preamble_exact,
        "verdict": verdict,
        "proceed": bool(verdict["proceed"]),
        "reasons": list(verdict["reasons"]),
        "d4_gain_rel": float(scored["model"]["settled_gain"]["by_direction"]["4"]),
        "d4_agreement_256": float(scored["model"]["agreement"]["256"]["by_direction"]["4"]),
        "d4_agreement_512": float(scored["model"]["agreement"]["512"]["by_direction"]["4"]),
        "measured_valid": measured_valid,
        "control_fails": control_fails,
        "deck_pass": deck_pass,
        "absolute_pass": absolute_pass,
        "cost_ok": cost_ok,
        "cost_summary": cost_summary,
        "pass": bool(
            preamble_exact
            and verdict["proceed"]
            and measured_valid
            and control_fails
            and deck_pass
            and absolute_pass
            and cost_ok
        ),
        "scored": deck_solve._json_safe(scored),
        "absolute": deck_solve._json_safe(absolute),
        "wall_s": perf_counter() - start,
    }
    deck_solve.write_json_atomic(receipt, out / deck_solve.PILOT_RECEIPT_FILE)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)

    p_freeze = sub.add_parser("freeze", help="re-freeze full/reduced plants with stimulus units into a new dir")
    p_freeze.add_argument("out", type=Path, help="new step-deck-v2 directory (refused if it exists)")
    p_freeze.add_argument("--stim-dir", type=Path, default=DEFAULT_STIM_DIR)
    p_freeze.add_argument("--v1-dir", type=Path, default=DEFAULT_V1_DIR)

    p_pilot = sub.add_parser("pilot-receipt", help="re-score v1 measured ref/d4 against the v2 freeze")
    p_pilot.add_argument("out", type=Path, help="step-deck-v2 directory")
    p_pilot.add_argument("--v1-dir", type=Path, default=DEFAULT_V1_DIR)

    args = parser.parse_args(argv)
    if args.stage == "freeze":
        doc = freeze(args.out, stim_dir=args.stim_dir, v1_dir=args.v1_dir)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "plan_sha256": doc["plan_sha256"],
                    "loads_sha256": doc["loads_sha256"],
                    "plants_sha256": doc["plants_sha256"],
                    "full_C_sha256": doc["full_C_sha256"],
                    "reduced_C_sha256": doc["reduced_C_sha256"],
                    "real_max_gain_change": doc["loo"]["real_max_gain_change"],
                    "stimulus_max_gain_change": doc["loo"]["stimulus_max_gain_change"],
                    "wall_s": round(doc["wall_s"], 3),
                },
                indent=2,
            )
        )
    else:
        receipt = write_pilot_receipt(args.out, v1_dir=args.v1_dir)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "pass": receipt["pass"],
                    "verdict": receipt["verdict"],
                    "d4_gain_rel": receipt["d4_gain_rel"],
                    "d4_agreement_256": receipt["d4_agreement_256"],
                    "d4_agreement_512": receipt["d4_agreement_512"],
                    "control_fails": receipt["control_fails"],
                    "control_settled_gain": receipt["scored"]["control"]["settled_gain"]["by_direction"]["4"],
                    "control_rmse_final_K": receipt["scored"]["control"]["rmse_final_K"]["by_direction"]["4"],
                    "wall_s": round(receipt["wall_s"], 3),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
