"""G79 independent step-deck CLI and host-side train-only plan stage.

`plan <out>` reads only the pinned truth-v2 record and the 12 train traces +
truth-v2 train site units (never opening cal traces or cases.npz), verifies
P0/D hashes and preflight invariants, and writes plan.json + loads.npz.

`solve <out> [--units ref,d4]` delegates to the separately pinned deck_solve
module so future evaluation code does not invalidate a completed pilot.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import platform
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import (
    cost,
    deck_score,
    deck_solve,
    direct_probe,
    floor,
    preamble_pilot,
    truth,
)
from opentsense import manifest
from opentsense.estimate.trace import gather_sites
from opentsense.stack import model

GRID = deck_solve.GRID
PREAMBLE_SLOTS = deck_solve.PREAMBLE_SLOTS
STEP_SLOTS = deck_solve.STEP_SLOTS
TOTAL_SLOTS = deck_solve.TOTAL_SLOTS
STEP_Q = deck_solve.STEP_Q
UNIT_NAMES = deck_solve.UNIT_NAMES
PILOT_UNITS = deck_solve.PILOT_UNITS
P0_SHA256 = deck_solve.P0_SHA256
D_SHA256 = deck_solve.D_SHA256
PLAN_FILE = deck_solve.PLAN_FILE
LOADS_FILE = deck_solve.LOADS_FILE
FREEZE_FILE = deck_solve.FREEZE_FILE
PLANTS_FILE = deck_solve.PLANTS_FILE
RECORD_FILE = deck_solve.RECORD_FILE
PILOT_RECEIPT_FILE = deck_solve.PILOT_RECEIPT_FILE
array_sha256 = deck_solve.array_sha256
load_plan = deck_solve.load_plan
load_freeze = deck_solve.load_freeze
solve = deck_solve.solve


def load_train_from_truth_v2(
    *,
    truth_record_path=None,
    truth_record_sha=None,
    truth_dir=None,
):
    """Select the 12 train programs from pinned truth-v2 before any array I/O.

    Opens only `dry/traces/<program>.npz` and `runs/truth-v2/<program>.npz`
    for train programs (verified via truth.read_unit). Never opens cal traces,
    cal site units, or G84's cases.npz archive.
    """
    rec_path = deck_solve.TRUTH_V2_RECORD if truth_record_path is None else Path(truth_record_path)
    rec_sha = deck_solve.TRUTH_V2_SHA if truth_record_sha is None else truth_record_sha
    t_dir = deck_solve.TRUTH_V2_DIR if truth_dir is None else Path(truth_dir)

    rec = json.loads(truth.read_pinned(rec_path, rec_sha))
    key = rec["key"]
    planned_all = key["planned"]
    units_all = rec["units"]
    dies = tuple(key["dies"])
    bins = tuple(key["bins_yx"])
    by, bx = bins
    sites = np.asarray(key["sites"], dtype=np.int64)
    if (
        rec.get("complete") is not True
        or dies != ("top", "bot")
        or key.get("slot_s") != GRID.dt
        or key.get("step_s") != GRID.step
        or key.get("preamble_slots") != PREAMBLE_SLOTS
        or key.get("preamble_rows") != PREAMBLE_SLOTS * GRID.m
        or key.get("image_id_expected_at_launch") != cost.IMAGE_ID
        or key.get("ice_commit") != cost.ICE_COMMIT
        or set(units_all) != set(planned_all)
        or len(sites) != 16
        or len(np.unique(sites, axis=0)) != len(sites)
    ):
        raise ValueError("pinned truth-v2 record differs from expected stack, cadence or preamble")

    # Select train inventory from JSON metadata BEFORE opening any array files.
    train_names = [p for p, meta in planned_all.items() if meta["split"] == "train"]
    if len(train_names) != 12 or len(planned_all) != 16:
        raise ValueError(f"expected 12 train of 16 planned programs, got {len(train_names)} of {len(planned_all)}")

    stack_rel = cost.STACK.relative_to(cost.ROOT).as_posix()
    stack_pin = key["inputs_sha256"][stack_rel]
    truth.check_inputs({cost.STACK: stack_pin})
    stack = model.load(cost.STACK)
    nx, ny = stack.grid
    if (
        stack.name != key["stack"]
        or stack.ambient_K != key["ambient_K"]
        or tuple(d.name for d in stack.dies) != dies
        or not (by > 0 and bx > 0 and ny % by == nx % bx == 0)
    ):
        raise ValueError("stack file disagrees with truth-v2 record")
    gather_sites({d: np.zeros((1, ny, nx)) for d in dies}, dies, sites)

    pins = {rec_path: rec_sha, cost.STACK: stack_pin}
    train_plan, train_workloads, train_raw = {}, {}, {}
    for program in train_names:
        meta = planned_all[program]
        slots = meta["slots"]
        trace_sha = meta["trace_sha256"]
        trace_path = cost.TRACES / f"{program}.npz"
        if type(slots) is not int or slots <= round(cost.EARLY_S / GRID.dt):
            raise ValueError(f"{program}: invalid train slot count {slots!r}")
        pins[trace_path] = trace_sha
        with np.load(BytesIO(truth.read_pinned(trace_path, trace_sha)), allow_pickle=False) as data:
            power = {d: data[f"{d}_W"] for d in dies}
            totals = data["rail_W"]
            times = data["slot_end_s"]
        if (
            not np.array_equal(times, GRID.sample_times(slots))
            or any(a.shape != (slots, by * bx) or not np.all(np.isfinite(a) & (a >= 0)) for a in power.values())
            or totals.shape != (slots, len(dies))
            or not np.allclose(totals, np.column_stack([a.sum(axis=1) for a in power.values()]), rtol=2e-15, atol=0)
        ):
            raise ValueError(f"{program}: train slot ends, bin powers or rail totals disagree")

        # Verify the completed truth-v2 train site unit using truth.read_unit.
        train_raw[program] = truth.read_unit(t_dir, program, meta, units_all[program], sites, dies, PREAMBLE_SLOTS)
        pins[t_dir / units_all[program]["site_file"]] = units_all[program]["site_sha256"]

        train_workloads[program] = (power, totals)
        train_plan[program] = {"split": "train", "slots": slots, "trace_sha256": trace_sha}

    return rec, pins, stack, sites, bins, train_plan, train_workloads, train_raw


def build_loads(
    p0,
    basis_d,
    prior,
    *,
    q=STEP_Q,
    preamble_slots=PREAMBLE_SLOTS,
    step_slots=STEP_SLOTS,
    p0_sha=None,
    d_sha=None,
):
    """Verify pinned P0/D hashes, coefficient reconstruction, and build the six unit loads."""
    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha
    p0 = np.asarray(p0, dtype=np.float64)
    basis_d = np.asarray(basis_d, dtype=np.float64)
    q_arr = np.asarray(q, dtype=np.float64)
    if array_sha256(p0) != expected_p0:
        raise ValueError(f"P0 SHA-256 mismatch: got {array_sha256(p0)}, expected {expected_p0}")
    if array_sha256(basis_d) != expected_d:
        raise ValueError(f"D SHA-256 mismatch: got {array_sha256(basis_d)}, expected {expected_d}")

    unit_powers, step_maps = deck_solve.derive_unit_loads(
        p0, basis_d, q=q_arr, preamble_slots=preamble_slots, step_slots=step_slots
    )
    n_bins = len(p0) // 2
    total_slots = preamble_slots + step_slots
    unit_meta = {}
    for idx, name in enumerate(UNIT_NAMES):
        direction = None if idx == 0 else idx - 1
        q_val = 0.0 if direction is None else float(q_arr[direction])
        step_map = step_maps[name]
        expected_coeff = np.zeros(len(q_arr), dtype=np.float64)
        if direction is not None:
            expected_coeff[direction] = q_val
        reconstructed = prior.coefficients(step_map - p0)
        if not np.allclose(reconstructed, expected_coeff, rtol=0, atol=1e-12):
            raise ValueError(f"{name}: step coefficient reconstruction failed")
        unit_meta[name] = {
            "direction": direction,
            "q_W": q_val,
            "preamble_slots": preamble_slots,
            "step_slots": step_slots,
            "total_slots": total_slots,
            "planned_rows": total_slots * GRID.m,
            "min_buried_bin_W": float(step_map[n_bins:].min()),
            "step_map_sha256": array_sha256(step_map),
            "load_top_sha256": array_sha256(unit_powers[name]["top"]),
            "load_bot_sha256": array_sha256(unit_powers[name]["bot"]),
        }
    return unit_powers, unit_meta


def plan(out, *, truth_record_path=None, truth_record_sha=None, truth_dir=None):
    """Host-side plan stage: build train-only P0/D from truth-v2, verify pins, write plan.json and loads.npz."""
    out = Path(out)
    plan_path = out / PLAN_FILE
    loads_path = out / LOADS_FILE
    if plan_path.exists() or loads_path.exists():
        raise FileExistsError(f"step-deck plan already exists in {out}")

    rec, pins, stack, sites, bins, train_plan, train_workloads, _ = load_train_from_truth_v2(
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

    unit_powers, unit_meta = build_loads(p0, basis_d, prior)

    code_paths = (
        Path(__file__).resolve(),
        Path(deck_solve.__file__).resolve(),
        Path(floor.__file__).resolve(),
        cost.ROOT / "opentsense/estimate/dynamic.py",
    )
    pins.update({p: manifest.file_sha256(p) for p in code_paths})
    truth.check_inputs(pins)

    out.mkdir(parents=True, exist_ok=True)
    arrays = {
        "P0": np.ascontiguousarray(p0, dtype="<f8"),
        "D": np.ascontiguousarray(basis_d, dtype="<f8"),
        "q": np.ascontiguousarray(STEP_Q, dtype="<f8"),
        "sites": sites,
        "dies": np.array(dies),
    }
    for name, maps in unit_powers.items():
        arrays[f"{name}_top_W"] = np.ascontiguousarray(maps["top"], dtype="<f8")
        arrays[f"{name}_bot_W"] = np.ascontiguousarray(maps["bot"], dtype="<f8")

    with TemporaryDirectory(prefix=".plan-", dir=out) as scratch:
        staged = Path(scratch) / LOADS_FILE
        np.savez_compressed(staged, **arrays)
        loads_sha = manifest.file_sha256(staged)
        staged.replace(loads_path)

    solver_pins = {k: v for k, v in rec["key"]["inputs_sha256"].items() if k.startswith("/opt/3d-ice/")}
    doc = {
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "grid_xy": list(stack.grid),
        "dies": list(dies),
        "bins_yx": list(bins),
        "sites": sites.tolist(),
        "slot_s": GRID.dt,
        "step_s": GRID.step,
        "preamble_slots": PREAMBLE_SLOTS,
        "step_slots": STEP_SLOTS,
        "total_slots": TOTAL_SLOTS,
        "planned_rows": TOTAL_SLOTS * GRID.m,
        "image_id_expected_at_launch": cost.IMAGE_ID,
        "ice_commit": cost.ICE_COMMIT,
        "p0_sha256": array_sha256(p0),
        "d_sha256": array_sha256(basis_d),
        "step_q_W": list(STEP_Q),
        "loads_file": LOADS_FILE,
        "loads_sha256": loads_sha,
        "units": unit_meta,
        "train_programs": sorted(train_plan),
        "inputs_sha256": {
            **solver_pins,
            **{p.relative_to(cost.ROOT).as_posix(): h for p, h in pins.items()},
        },
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "platform": platform.machine(),
            "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
        },
    }
    deck_solve.write_json_atomic(doc, plan_path)
    return doc


def freeze(out, *, truth_record_path=None, truth_record_sha=None, truth_dir=None, p0_sha=None, d_sha=None):
    """Host-side freeze stage: fit and pin train-only full/reduced plants before any step-deck solve."""
    out = Path(out)
    freeze_path = out / FREEZE_FILE
    plants_path = out / PLANTS_FILE
    if freeze_path.exists() or plants_path.exists():
        raise FileExistsError(f"frozen plants already exist in {out}")

    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha
    rec, pins, stack, sites, _, train_plan, train_workloads, train_raw = load_train_from_truth_v2(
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
    if array_sha256(p0) != expected_p0:
        raise ValueError(f"P0 SHA-256 mismatch: got {array_sha256(p0)}, expected {expected_p0}")
    if array_sha256(basis_d) != expected_d:
        raise ValueError(f"D SHA-256 mismatch: got {array_sha256(basis_d)}, expected {expected_d}")

    traces, sensor_ref = deck_score.train_traces(
        train_plan, train_workloads, train_raw, stack.ambient_K, p0, prior, prefix=PREAMBLE_SLOTS
    )
    frozen = deck_score.freeze_plants(traces, train_raw, stack.ambient_K, prefix=PREAMBLE_SLOTS)
    full = frozen["full"]
    reduced = frozen["reduced"]
    poles_arr = np.ascontiguousarray(frozen["poles_s"], dtype="<f8")
    sensor_ref_arr = np.ascontiguousarray(sensor_ref, dtype="<f8")

    code_paths = (
        Path(__file__).resolve(),
        Path(deck_solve.__file__).resolve(),
        Path(deck_score.__file__).resolve(),
        Path(direct_probe.__file__).resolve(),
        Path(floor.__file__).resolve(),
        cost.ROOT / "opentsense/estimate/dynamic.py",
    )
    pins.update({p: manifest.file_sha256(p) for p in code_paths})
    truth.check_inputs(pins)

    out.mkdir(parents=True, exist_ok=True)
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
    with TemporaryDirectory(prefix=".freeze-", dir=out) as scratch:
        staged = Path(scratch) / PLANTS_FILE
        np.savez_compressed(staged, **arrays)
        plants_sha = manifest.file_sha256(staged)
        staged.replace(plants_path)

    solver_pins = {k: v for k, v in rec["key"]["inputs_sha256"].items() if k.startswith("/opt/3d-ice/")}
    doc = {
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "sites": sites.tolist(),
        "preamble_slots": PREAMBLE_SLOTS,
        "p0_sha256": array_sha256(p0),
        "d_sha256": array_sha256(basis_d),
        "tau1_s": float(frozen["tau1_s"]),
        "tau1_range_s": [float(v) for v in frozen["tau1_range_s"]],
        "poles_s": [float(v) for v in frozen["poles_s"]],
        "plants_file": PLANTS_FILE,
        "plants_sha256": plants_sha,
        "full_A_sha256": array_sha256(arrays["full_A"]),
        "full_B_sha256": array_sha256(arrays["full_B"]),
        "full_C_sha256": array_sha256(arrays["full_C"]),
        "reduced_A_sha256": array_sha256(arrays["reduced_A"]),
        "reduced_B_sha256": array_sha256(arrays["reduced_B"]),
        "reduced_C_sha256": array_sha256(arrays["reduced_C"]),
        "sensor_ref_sha256": array_sha256(arrays["sensor_ref"]),
        "train_programs": sorted(train_plan),
        "inputs_sha256": {
            **solver_pins,
            **{p.relative_to(cost.ROOT).as_posix(): h for p, h in pins.items()},
        },
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "platform": platform.machine(),
            "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
        },
    }
    deck_solve.write_json_atomic(doc, freeze_path)
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)
    p_plan = sub.add_parser("plan", help="build and verify the six step-deck loads from train data only")
    p_plan.add_argument("out", type=Path, help="new step-deck directory")
    p_freeze = sub.add_parser("freeze", help="freeze train-only full and reduced plants before solving")
    p_freeze.add_argument("out", type=Path, help="step-deck directory")
    p_solve = sub.add_parser("solve", help="run selected step-deck units in the pinned G94 image")
    p_solve.add_argument("out", type=Path, help="planned and frozen step-deck directory")
    p_solve.add_argument("--units", default=None, help="comma-separated subset of ref,d0,d1,d2,d3,d4 (e.g. ref,d4)")
    p_receipt = sub.add_parser("pilot-receipt", help="score verified pilot units against frozen plants and write pilot_receipt.json")
    p_receipt.add_argument("out", type=Path, help="step-deck directory with completed ref and d4 pilot units")
    args = parser.parse_args()
    if args.stage == "plan":
        plan(args.out)
    elif args.stage == "freeze":
        freeze(args.out)
    elif args.stage == "pilot-receipt":
        deck_solve.write_pilot_receipt(args.out)
    else:
        deck_solve.solve_main(args.out, args.units)
