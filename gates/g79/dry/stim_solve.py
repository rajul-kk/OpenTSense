"""G79 Amendment 2 stimulus truth runner in the pinned G94 image.

Builds the six train-side random-dwell stimulus units (seeds 100-105: 620-slot
train preamble + 1,040 stimulus slots) from pinned step-deck-v1 P0/D and
`excite_probe.dwell_stimulus`, verifies every unit's `stimulus_sha256` and
excitation criteria against pinned `dry/record/excite-probe-v3.json` (`designs[3]`),
and solves each unit with the same 3D-ICE runner, time grid, sensor-lag readout,
atomic checkpointing, and resume semantics as `deck_solve.py`.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import platform
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import cost, deck_solve, excite_probe, floor, truth
from opentsense import manifest
from opentsense.stack import model

GRID = deck_solve.GRID
PREAMBLE_SLOTS = deck_solve.PREAMBLE_SLOTS
STIM_SLOTS = excite_probe.STIM_SLOTS
TOTAL_SLOTS = PREAMBLE_SLOTS + STIM_SLOTS
LEVEL_FRACTION = excite_probe.LEVEL_FRACTION
DWELL_SLOTS = (160, 520)
SEEDS = (100, 101, 102, 103, 104, 105)
UNIT_NAMES = tuple(f"s{seed}" for seed in SEEDS)
UNIT_SEED = dict(zip(UNIT_NAMES, SEEDS, strict=True))
MIN_NONZERO_SHARE = 0.10
MAX_PLANTED_GAIN_ERR = 0.05

PROBE_RECORD = Path(__file__).resolve().parent / "record/excite-probe-v3.json"
PROBE_SHA256 = "060e518c3dcba3a4dccfee4a2f731d7e45cef1fb55bd14f905819661a2e2d1f3"
PROBE_DESIGN_INDEX = 3
STEP_DECK_V1_DIR = cost.ROOT / "gates/g79/runs/step-deck-v1"
STEP_DECK_V1_PLAN_SHA256 = "40825c1279fc6345d947dc102da5db0658cdada5cdcd3730c78dbdf0e3da30ad"
RECORD_FILE = deck_solve.RECORD_FILE
SOLVE_CODE = (
    *deck_solve.SOLVE_CODE,
    "gates/g79/dry/deck_solve.py",
    "gates/g79/dry/excite_probe.py",
    "gates/g79/dry/floor.py",
)


def parse_units(spec):
    if spec is None:
        return UNIT_NAMES
    names = tuple(s.strip() for s in spec.split(",") if s.strip()) if isinstance(spec, str) else tuple(spec)
    if not names or len(set(names)) != len(names) or any(n not in UNIT_SEED for n in names):
        raise ValueError(f"units must be a nonempty subset of {UNIT_NAMES}, got {spec!r}")
    return names


def load_probe_spec(
    probe_path=PROBE_RECORD,
    *,
    probe_sha=PROBE_SHA256,
    design_index=PROBE_DESIGN_INDEX,
    seeds=SEEDS,
    stim_slots=STIM_SLOTS,
    dwell_slots=DWELL_SLOTS,
    level_fraction=LEVEL_FRACTION,
    q=deck_solve.STEP_Q,
    max_planted_gain_err=MAX_PLANTED_GAIN_ERR,
):
    """Authenticate `excite-probe-v3.json` and validate the Amendment 2 six-unit design row."""
    probe_path = Path(probe_path)
    raw = truth.read_pinned(probe_path, probe_sha) if probe_sha is not None else probe_path.read_bytes()
    digest = sha256(raw).hexdigest()
    doc = json.loads(raw)
    designs = doc.get("designs")
    if not isinstance(designs, list) or not (0 <= design_index < len(designs)):
        raise ValueError(f"{probe_path}: missing designs[{design_index}]")
    row = designs[design_index]
    expected_amp = (float(level_fraction) * np.abs(np.asarray(q, dtype=np.float64))).tolist()
    stim_meta = doc.get("stimulus", {})
    hashes = row.get("stimulus_sha256")
    gain_err = row.get("gain_rel_err_A_exact")
    if (
        row.get("units") != len(seeds)
        or row.get("seeds") != list(seeds)
        or row.get("dwell_slots") != list(dwell_slots)
        or stim_meta.get("slots") != stim_slots
        or not np.allclose(stim_meta.get("a_W", []), expected_amp, rtol=0, atol=1e-15)
        or not isinstance(hashes, list)
        or len(hashes) != len(seeds)
        or any(not isinstance(h, str) or len(h) != 64 for h in hashes)
    ):
        raise ValueError(f"{probe_path}: designs[{design_index}] disagrees with Amendment 2 stimulus specification")
    if (
        not isinstance(gain_err, list)
        or len(gain_err) != len(expected_amp)
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v) for v in gain_err)
        or max(gain_err) > max_planted_gain_err
    ):
        raise ValueError(
            f"{probe_path}: designs[{design_index}] fails Amendment 2 planted-recovery criterion "
            f"(max={max(gain_err) if gain_err else None!r} > {max_planted_gain_err})"
        )
    return doc, row, digest


def load_pinned_basis(
    step_deck_dir=STEP_DECK_V1_DIR,
    *,
    plan_sha=STEP_DECK_V1_PLAN_SHA256,
    p0_sha=None,
    d_sha=None,
    deck_preamble_slots=None,
    deck_step_slots=None,
):
    """Load and authenticate P0, D, sites, dies, and bins from pinned step-deck-v1 plan/loads."""
    step_deck_dir = Path(step_deck_dir)
    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha
    plan_doc, loaded_plan_sha, _, sites, dies, bins = deck_solve.load_plan(
        step_deck_dir,
        p0_sha=expected_p0,
        d_sha=expected_d,
        preamble_slots=deck_preamble_slots,
        step_slots=deck_step_slots,
    )
    if plan_sha is not None and loaded_plan_sha != plan_sha:
        raise ValueError(f"{step_deck_dir / deck_solve.PLAN_FILE} SHA-256 {loaded_plan_sha} != expected {plan_sha}")
    loads_bytes = truth.read_pinned(step_deck_dir / deck_solve.LOADS_FILE, plan_doc["loads_sha256"])
    with np.load(BytesIO(loads_bytes), allow_pickle=False) as data:
        p0 = np.asarray(data["P0"], dtype=np.float64)
        basis_d = np.asarray(data["D"], dtype=np.float64)
    if deck_solve.array_sha256(p0) != expected_p0 or deck_solve.array_sha256(basis_d) != expected_d:
        raise ValueError("loaded P0 or D disagrees with pinned SHA-256")
    return plan_doc, loaded_plan_sha, p0, basis_d, sites, dies, bins


def build_stimulus_units(
    p0,
    basis_d,
    expected_hashes,
    *,
    seeds=SEEDS,
    preamble_slots=PREAMBLE_SLOTS,
    stim_slots=STIM_SLOTS,
    dwell_slots=DWELL_SLOTS,
    level_fraction=LEVEL_FRACTION,
    q=deck_solve.STEP_Q,
    min_nonzero_share=MIN_NONZERO_SHARE,
):
    """Build all stimulus unit power maps from `excite_probe.dwell_stimulus` and verify every hash and criterion."""
    p0 = np.asarray(p0, dtype=np.float64)
    basis_d = np.asarray(basis_d, dtype=np.float64)
    q_arr = np.asarray(q, dtype=np.float64)
    if (
        p0.ndim != 1
        or len(p0) == 0
        or len(p0) % 2 != 0
        or basis_d.shape != (len(p0), len(q_arr))
        or len(expected_hashes) != len(seeds)
        or not (np.isfinite(p0).all() and np.isfinite(basis_d).all() and np.isfinite(q_arr).all())
        or np.any(q_arr == 0)
        or preamble_slots < 1
        or stim_slots < 1
    ):
        raise ValueError("invalid P0, D, q, seeds or slot counts for stimulus batch")

    n_bins = len(p0) // 2
    top_ref = p0[:n_bins]
    bot_ref = p0[n_bins:]
    d_top = basis_d[:n_bins]
    d_bot = basis_d[n_bins:]
    if not np.allclose(d_top, 0.0, rtol=0, atol=1e-12):
        raise ValueError("top-die basis D[:n_bins] must be zero so top die stays fixed at P0")
    if np.any(top_ref < 0) or np.any(bot_ref < 0):
        raise ValueError("P0 contains negative bin powers")

    amp = float(level_fraction) * np.abs(q_arr)
    total_slots = preamble_slots + stim_slots
    unit_powers = {}
    unit_stim_u = {}
    unit_meta = {}

    for seed, exp_sha in zip(seeds, expected_hashes, strict=True):
        name = f"s{seed}"
        stim_u = np.ascontiguousarray(
            excite_probe.dwell_stimulus(bot_ref, d_bot, amp, stim_slots, dwell_slots, seed),
            dtype="<f8",
        )
        got_sha = deck_solve.array_sha256(stim_u)
        if got_sha != exp_sha:
            raise ValueError(f"{name} (seed={seed}): stimulus_sha256 {got_sha} != probe record {exp_sha}")

        nz_share = np.mean(stim_u != 0, axis=0)
        if np.any(nz_share < min_nonzero_share):
            raise ValueError(
                f"{name}: direction nonzero share {nz_share.tolist()} below Amendment 2 minimum {min_nonzero_share}"
            )

        stim_bot = bot_ref[None, :] + stim_u @ d_bot.T
        if not np.isfinite(stim_bot).all() or np.any(stim_bot < 0):
            raise ValueError(f"{name}: negative or nonfinite buried bin power (min={float(stim_bot.min()):.6g} W)")

        top_arr = np.ascontiguousarray(np.repeat(top_ref[None, :], total_slots, axis=0), dtype="<f8")
        bot_arr = np.ascontiguousarray(
            np.concatenate([np.repeat(bot_ref[None, :], preamble_slots, axis=0), stim_bot], axis=0),
            dtype="<f8",
        )
        unit_powers[name] = {"top": top_arr, "bot": bot_arr}
        unit_stim_u[name] = stim_u
        unit_meta[name] = {
            "seed": int(seed),
            "preamble_slots": int(preamble_slots),
            "stim_slots": int(stim_slots),
            "total_slots": int(total_slots),
            "planned_rows": int(total_slots * GRID.m),
            "dwell_slots": [int(dwell_slots[0]), int(dwell_slots[1])],
            "a_W": amp.tolist(),
            "stimulus_sha256": got_sha,
            "load_top_sha256": deck_solve.array_sha256(top_arr),
            "load_bot_sha256": deck_solve.array_sha256(bot_arr),
            "min_buried_bin_W": float(stim_bot.min()),
            "unit_nonzero_share": nz_share.tolist(),
            "unit_stimulus_rms_W": np.sqrt(np.mean(stim_u**2, axis=0)).tolist(),
        }
    return unit_powers, unit_stim_u, unit_meta


def verify_unit_output(out, name, planned, unit, sites, dies, ambient_K):
    """Verify a completed stimulus unit archive against its plan, hashes, timing, and lagged readout."""
    file_name = f"{name}.npz"
    n_rows = planned["planned_rows"]
    preamble_rows = planned["preamble_slots"] * GRID.m
    if (
        unit.get("state") != "done"
        or unit.get("site_file") != file_name
        or unit.get("seed") != planned["seed"]
        or unit.get("stimulus_sha256") != planned["stimulus_sha256"]
        or unit.get("load_top_sha256") != planned["load_top_sha256"]
        or unit.get("load_bot_sha256") != planned["load_bot_sha256"]
        or unit.get("step_s") != GRID.step
        or unit.get("site_reduction_exact") is not True
        or unit.get("planned_rows") != n_rows
        or unit.get("preamble_rows") != preamble_rows
        or unit.get("observed_rows_by_die") != dict.fromkeys(dies, n_rows)
    ):
        raise ValueError(f"{name}: missing or invalid completed stimulus unit")
    data_bytes = truth.read_pinned(Path(out) / file_name, unit["site_sha256"])
    with np.load(BytesIO(data_bytes), allow_pickle=False) as data:
        temps = data["temperature_K"]
        expected_samples = preamble_rows + GRID.sample_rows(planned["stim_slots"])
        expected_lagged = floor.slot_truth(temps - ambient_K)[expected_samples]
        if (
            temps.shape != (n_rows, len(sites))
            or not np.isfinite(temps).all()
            or not np.array_equal(data["sites"], sites)
            or not np.array_equal(data["dies"], dies)
            or not np.array_equal(data["time_s"], GRID.row_times(planned["total_slots"]))
            or not np.array_equal(data["slot_sample_rows"], expected_samples)
            or int(data["preamble_rows"].item()) != preamble_rows
            or int(data["seed"].item()) != planned["seed"]
            or deck_solve.array_sha256(data["stimulus_u"]) != planned["stimulus_sha256"]
            or not np.array_equal(data["lagged_slot_rise_K"], expected_lagged)
        ):
            raise ValueError(f"{name}: site archive rows, timing, stimulus, or lagged readout differs from plan")
    return temps


def solve_code_pins(solve_code=SOLVE_CODE):
    this = Path(__file__).resolve()
    return {p: manifest.file_sha256(p) for p in (this, *(cost.ROOT / rel for rel in solve_code))}


def preflight(
    *,
    probe_path=PROBE_RECORD,
    probe_sha=PROBE_SHA256,
    step_deck_dir=STEP_DECK_V1_DIR,
    step_deck_plan_sha=STEP_DECK_V1_PLAN_SHA256,
    p0_sha=None,
    d_sha=None,
):
    """Host-safe preflight: verify probe pins, P0/D, all six stimulus_sha256 hashes, and excitation criteria."""
    _, design_row, probe_digest = load_probe_spec(probe_path, probe_sha=probe_sha)
    plan_doc, plan_sha, p0, basis_d, _, _, _ = load_pinned_basis(
        step_deck_dir, plan_sha=step_deck_plan_sha, p0_sha=p0_sha, d_sha=d_sha
    )
    _, _, unit_meta = build_stimulus_units(p0, basis_d, design_row["stimulus_sha256"])
    return {
        "ok": True,
        "probe_sha256": probe_digest,
        "step_deck_plan_sha256": plan_sha,
        "p0_sha256": plan_doc["p0_sha256"],
        "d_sha256": plan_doc["d_sha256"],
        "units": unit_meta,
    }


def solve(
    out,
    units=None,
    *,
    probe_path=PROBE_RECORD,
    probe_sha=PROBE_SHA256,
    step_deck_dir=STEP_DECK_V1_DIR,
    step_deck_plan_sha=STEP_DECK_V1_PLAN_SHA256,
    p0_sha=None,
    d_sha=None,
    preamble_slots=PREAMBLE_SLOTS,
    stim_slots=STIM_SLOTS,
    dwell_slots=DWELL_SLOTS,
    deck_preamble_slots=None,
    deck_step_slots=None,
    min_nonzero_share=MIN_NONZERO_SHARE,
    solve_code=SOLVE_CODE,
    peak_file=None,
):
    """Solve selected Amendment 2 stimulus units in the pinned G94 image with atomic per-unit resume."""
    out = Path(out)
    selected = parse_units(units)
    probe_path = Path(probe_path)
    step_deck_dir = Path(step_deck_dir)

    _, design_row, probe_digest = load_probe_spec(
        probe_path,
        probe_sha=probe_sha,
        stim_slots=stim_slots,
        dwell_slots=dwell_slots,
    )
    plan_doc, plan_sha, p0, basis_d, sites, dies, bins = load_pinned_basis(
        step_deck_dir,
        plan_sha=step_deck_plan_sha,
        p0_sha=p0_sha,
        d_sha=d_sha,
        deck_preamble_slots=deck_preamble_slots,
        deck_step_slots=deck_step_slots,
    )
    unit_powers, unit_stim_u, unit_meta = build_stimulus_units(
        p0,
        basis_d,
        design_row["stimulus_sha256"],
        preamble_slots=preamble_slots,
        stim_slots=stim_slots,
        dwell_slots=dwell_slots,
        min_nonzero_share=min_nonzero_share,
    )

    pilot = json.loads(truth.read_pinned(truth.PILOT, truth.PILOT_SHA))
    exe, solver_pins = truth.pinned_solver(pilot)
    peak_path = truth.PEAK_FILE if peak_file is None else Path(peak_file)

    stack_rel = cost.STACK.relative_to(cost.ROOT).as_posix()
    stack_pin = plan_doc["inputs_sha256"][stack_rel]
    truth.check_inputs({cost.STACK: stack_pin})
    stack = model.load(cost.STACK)
    if (
        stack.name != plan_doc["stack"]
        or stack.ambient_K != plan_doc["ambient_K"]
        or list(stack.grid) != plan_doc["grid_xy"]
        or tuple(d.name for d in stack.dies) != dies
    ):
        raise ValueError("stack file disagrees with step-deck plan.json")

    code_pins = solve_code_pins(solve_code)
    pins = {
        probe_path: probe_digest,
        step_deck_dir / deck_solve.PLAN_FILE: plan_sha,
        step_deck_dir / deck_solve.LOADS_FILE: plan_doc["loads_sha256"],
        cost.STACK: stack_pin,
        **code_pins,
        **solver_pins,
    }
    truth.check_inputs(pins)

    key = {
        "stage": "g79_amendment2_stimulus",
        "probe_sha256": probe_digest,
        "probe_design_index": PROBE_DESIGN_INDEX,
        "step_deck_plan_sha256": plan_sha,
        "step_deck_loads_sha256": plan_doc["loads_sha256"],
        "p0_sha256": plan_doc["p0_sha256"],
        "d_sha256": plan_doc["d_sha256"],
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "dies": list(dies),
        "bins_yx": list(bins),
        "sites": sites.tolist(),
        "slot_s": GRID.dt,
        "step_s": GRID.step,
        "sensor_tau_s": floor.SENSOR_TAU_S,
        "preamble_slots": int(preamble_slots),
        "stim_slots": int(stim_slots),
        "total_slots": int(preamble_slots + stim_slots),
        "dwell_slots": [int(dwell_slots[0]), int(dwell_slots[1])],
        "level_fraction": float(LEVEL_FRACTION),
        "image_id_expected_at_launch": cost.IMAGE_ID,
        "ice_commit": cost.ICE_COMMIT,
        "planned": unit_meta,
        "inputs_sha256": {
            **truth.solver_hashes(pilot),
            **{p.relative_to(cost.ROOT).as_posix(): h for p, h in code_pins.items()},
            stack_rel: stack_pin,
        },
        "runtime": {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.machine()},
    }

    out.mkdir(parents=True, exist_ok=True)
    record_path = out / RECORD_FILE
    record = json.loads(record_path.read_bytes()) if record_path.exists() else {"key": key, "units": {}, "complete": False}
    units_rec = record["units"]
    if record["key"] != key or not units_rec.keys() <= set(UNIT_NAMES):
        raise ValueError("stimulus solve resume inputs or inventory changed")

    for name, unit in units_rec.items():
        if unit.get("state") == "done":
            verify_unit_output(out, name, unit_meta[name], unit, sites, dies, stack.ambient_K)

    if record["complete"] is True:
        if set(units_rec) != set(UNIT_NAMES) or any(u["state"] != "done" for u in units_rec.values()):
            raise ValueError("stimulus completion marker disagrees with the units")
        return record

    start = perf_counter()
    peak_so_far = record.get("peak_ram_bytes", 0)
    elapsed = record.get("wall_s", 0.0)

    def read_peak():
        return int(peak_path.read_text(encoding="ascii").strip())

    def checkpoint(*, verify_inputs=True):
        if verify_inputs:
            truth.check_inputs(pins)
        record.update(
            wall_s=elapsed + perf_counter() - start,
            peak_ram_bytes=max(peak_so_far, read_peak()),
            peak_ram_source="private cgroup v2 memory.peak, including page cache",
        )
        deck_solve.write_json_atomic(record, record_path)

    checkpoint()
    for name in selected:
        planned = unit_meta[name]
        previous = units_rec.get(name, {})
        if previous.get("state") == "done":
            continue
        history = list(previous.get("attempts", []))
        attempt_no = len(history) + 1
        attempt_entry = {"attempt": attempt_no, "state": "running"}
        history.append(attempt_entry)
        unit = {
            "state": "running",
            "attempts": history,
            "seed": planned["seed"],
            "stimulus_sha256": planned["stimulus_sha256"],
            "load_top_sha256": planned["load_top_sha256"],
            "load_bot_sha256": planned["load_bot_sha256"],
        }
        units_rec[name] = unit
        checkpoint()

        total_slots = planned["total_slots"]
        preamble_rows = planned["preamble_slots"] * GRID.m
        sample_rows = preamble_rows + GRID.sample_rows(planned["stim_slots"])
        print(
            f"{name} (seed={planned['seed']}): {planned['preamble_slots']} preamble + "
            f"{planned['stim_slots']} stim slots, {planned['planned_rows']} rows",
            flush=True,
        )
        unit_start = perf_counter()
        with TemporaryDirectory(prefix=f".scratch-{name}-", dir=out) as scratch:
            work = Path(scratch)
            try:
                temps, stage = cost.run_resolution(work, stack, sites, unit_powers[name], bins, total_slots, GRID, exe)
                truth.check_inputs(pins)
                lagged_rise = floor.slot_truth(temps - stack.ambient_K)[sample_rows]
                file_name = f"{name}.npz"
                staged = work / file_name
                np.savez_compressed(
                    staged,
                    temperature_K=temps,
                    time_s=GRID.row_times(total_slots),
                    sites=sites,
                    dies=np.array(dies),
                    slot_sample_rows=sample_rows,
                    preamble_rows=preamble_rows,
                    seed=planned["seed"],
                    stimulus_u=unit_stim_u[name],
                    lagged_slot_rise_K=lagged_rise,
                )
                digest = manifest.file_sha256(staged)
                size = staged.stat().st_size
                candidate = {
                    **unit,
                    **stage,
                    "state": "done",
                    "site_file": file_name,
                    "site_sha256": digest,
                    "retained_site_bytes": size,
                    "preamble_rows": preamble_rows,
                }
                verify_unit_output(work, name, planned, candidate, sites, dies, stack.ambient_K)
                staged.replace(out / file_name)
                attempt_entry.update(state="done", elapsed_s=perf_counter() - unit_start, peak_ram_bytes=read_peak())
                unit.update(candidate, elapsed_s=attempt_entry["elapsed_s"])
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                scratch_bytes = cost.directory_bytes(work)
                dt = perf_counter() - unit_start
                attempt_entry.update(
                    state="failed",
                    error=repr(exc),
                    elapsed_s=dt,
                    scratch_bytes_at_failure=scratch_bytes,
                    peak_ram_bytes=read_peak(),
                )
                unit.update(
                    state="failed",
                    error=repr(exc),
                    elapsed_s=dt,
                    scratch_bytes_at_failure=scratch_bytes,
                )
                print(f"{name}: {exc}", file=sys.stderr, flush=True)
                checkpoint(verify_inputs=False)
                truth.check_inputs(pins)
            else:
                checkpoint()

    all_done = set(units_rec) == set(UNIT_NAMES) and all(u["state"] == "done" for u in units_rec.values())
    if all_done:
        for name in UNIT_NAMES:
            verify_unit_output(out, name, unit_meta[name], units_rec[name], sites, dies, stack.ambient_K)
    record["complete"] = all_done
    checkpoint()
    if any(units_rec.get(n, {}).get("state") != "done" for n in selected):
        raise SystemExit("some stimulus units failed; resume with the same inputs and output directory")
    return record


def solve_main(out, units=None):
    import fcntl  # Linux-only lock inside the pinned G94 image.

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return solve(out, units)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)
    sub.add_parser("preflight", help="verify probe hashes, P0/D, stimulus_sha256, and excitation criteria")
    p_solve = sub.add_parser("solve", help="run selected Amendment 2 stimulus units in the pinned G94 image")
    p_solve.add_argument("out", type=Path, help="versioned stimulus output directory")
    p_solve.add_argument("--units", default=None, help="comma-separated subset of s100..s105 (e.g. s100)")
    args = parser.parse_args()
    if args.stage == "preflight":
        print(json.dumps(preflight(), indent=2))
    else:
        solve_main(args.out, args.units)
