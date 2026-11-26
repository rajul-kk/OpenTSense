"""Solve the authenticated G79 train/cal batch once per program in the pinned G94 image."""

import argparse
import json
import platform
import shutil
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

from gates.g79.dry import cost
from opentsense import manifest
from opentsense.estimate.trace import SlotGrid, gather_sites
from opentsense.estimate.workload import dry_programs
from opentsense.stack import model

GRID = SlotGrid(cost.SLOT_S, cost.STEPS_S[0])
PILOT = Path(__file__).resolve().parent / "record/cost-v1.json"
PILOT_SHA = "1036b0186b610934bbcf8f64606fc66f257164a320636c2a37dbf372a564ab03"
COMMIT_FILE = Path("/opt/3d-ice/COMMIT")
PEAK_FILE = Path("/sys/fs/cgroup/memory.peak")
CODE = (
    "gates/g79/dry/cost.py", "opentsense/estimate/trace.py", "opentsense/estimate/workload.py",
    "opentsense/stack/to_3dice.py", "opentsense/stack/model.py", "opentsense/thermal/run.py",
)


def read_pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"{path} differs from its pinned SHA-256")
    return data


def check_inputs(pins):
    for path, digest in pins.items():
        if manifest.file_sha256(path) != digest:
            raise ValueError(f"{path} changed from its pinned SHA-256")


def load_batch():
    """Preflight all 16 traces before a solve. Open only split/site metadata from G84's archive."""
    pilot = json.loads(read_pinned(PILOT, PILOT_SHA))
    source = pilot["inputs_sha256"]
    paths = (cost.TRACES / "manifest.json", cost.G84 / "dry/cases.json", cost.G84 / "dry/cases.npz",
             cost.G84 / "record/result.json", cost.STACK)
    pins = {p: source[p.relative_to(cost.ROOT).as_posix()] for p in paths}
    batch, cases, case_archive, record = (read_pinned(p, pins[p]) for p in paths[:-1])
    batch, cases, record = map(json.loads, (batch, cases, record))
    with np.load(BytesIO(case_archive), allow_pickle=False) as data:
        splits = dry_programs(cases, record, data["group"], data["split"])
        sites = data["sensors"]
        site_dies = tuple(data["dies"])
        site_stack = data["stack_id"].item()
    check_inputs({cost.STACK: pins[cost.STACK]})
    stack = model.load(cost.STACK)
    dies = tuple(d.name for d in stack.dies)
    nx, ny = stack.grid
    by, bx = bins = tuple(batch["bins_yx"])
    units = batch["programs"]
    if (batch["complete"] is not True or batch["g84_case_set_sha256"] != cases["sha256"]
            or set(units) != set(splits) or (list(splits.values()).count("train"), len(splits)) != (12, 16)
            or batch["stack"] != stack.name or site_stack != stack.name or tuple(batch["dies"]) != dies
            or site_dies != dies or batch["grid_cells_yx"] != [ny, nx] or batch["slot_s"] != GRID.dt
            or batch["bin_order"] != "row-major from lower edge" or not (
                by > 0 and bx > 0 and ny % by == nx % bx == 0)):
        raise ValueError("trace manifest differs from the G84 stack, grid or train/cal inventory")
    gather_sites({d: np.zeros((1, ny, nx)) for d in dies}, dies, sites)
    if len(sites) != 16 or len(np.unique(sites, axis=0)) != len(sites):
        raise ValueError("expected 16 distinct registered G84 sites")

    plan, workloads = {}, {}
    for program, split in splits.items():
        unit = units[program]
        path = cost.TRACES / f"{program}.npz"
        slots = unit["slots"]
        if (unit["split"] != split or unit["file"] != path.name
                or type(slots) is not int or slots <= round(cost.EARLY_S / GRID.dt)):
            raise ValueError(f"{program}: trace split, filename or slot count disagrees with the plan")
        pins[path] = unit["sha256"]
        with np.load(BytesIO(read_pinned(path, pins[path])), allow_pickle=False) as data:
            power = {d: data[f"{d}_W"] for d in dies}
            totals = data["rail_W"]
            times = data["slot_end_s"]
        if (not np.array_equal(times, GRID.sample_times(slots))
                or any(a.shape != (slots, by * bx) or not np.all(np.isfinite(a) & (a >= 0)) for a in power.values())
                or totals.shape != (slots, len(dies))
                or not np.allclose(totals, np.column_stack([a.sum(axis=1) for a in power.values()]),
                                   rtol=2e-15, atol=0)):
            raise ValueError(f"{program}: slot ends, bin powers or rail totals disagree")
        workloads[program] = power, totals
        plan[program] = {"split": split, "slots": slots, "trace_sha256": pins[path]}
    pins[PILOT] = PILOT_SHA
    return pilot, pins, stack, sites, bins, plan, workloads


def pinned_solver(pilot):
    exe = shutil.which(cost.ICE_EXE)
    if (exe is None or not PEAK_FILE.is_file()
            or Path(exe).resolve() != (COMMIT_FILE.parent / "bin/3D-ICE-Emulator").resolve()):
        raise RuntimeError("use the pinned G94 image in a fresh private cgroup v2")
    exe = Path(exe).resolve()
    pins = {p: pilot["inputs_sha256"][p.as_posix()] for p in (COMMIT_FILE, exe)}
    if read_pinned(COMMIT_FILE, pins[COMMIT_FILE]).decode().strip() != cost.ICE_COMMIT:
        raise RuntimeError("unexpected 3D-ICE commit")
    if pilot["expected_image_id"] != cost.IMAGE_ID or pilot["ice_commit"] != cost.ICE_COMMIT:
        raise RuntimeError("unexpected image or solver pin in cost.py")
    check_inputs(pins)
    return exe, pins


def site_array(path, digest, sites, dies, slots):
    with np.load(BytesIO(read_pinned(path, digest)), allow_pickle=False) as data:
        temps = data["temperature_K"]
        if (temps.shape != (slots * GRID.m, len(sites)) or not np.isfinite(temps).all()
                or not np.array_equal(data["sites"], sites) or not np.array_equal(data["dies"], dies)
                or not np.array_equal(data["time_s"], GRID.row_times(slots))
                or not np.array_equal(data["slot_sample_rows"], GRID.sample_rows(slots))):
            raise ValueError(f"{path}: site data, row count or timing differs from the plan")
    return temps


def read_unit(out, program, planned, unit, sites, dies):
    name = f"{program}.npz"
    n_rows = planned["slots"] * GRID.m
    if (unit.get("state") != "done" or unit.get("site_file") != name
            or unit.get("trace_sha256") != planned["trace_sha256"] or unit.get("step_s") != GRID.step
            or unit.get("site_reduction_exact") is not True or unit.get("planned_rows") != n_rows
            or unit.get("observed_rows_by_die") != dict.fromkeys(dies, n_rows)):
        raise ValueError(f"{program}: missing or invalid completed truth unit")
    return site_array(out / name, unit["site_sha256"], sites, dies, planned["slots"])


def code_pins(pilot):
    this = Path(__file__).resolve()
    return {this: manifest.file_sha256(this), **{cost.ROOT / p: pilot["inputs_sha256"][p] for p in CODE}}


def solver_hashes(pilot):
    return {p: h for p, h in pilot["inputs_sha256"].items() if p.startswith("/opt/3d-ice/")}


def record_key(stack, sites, bins, plan, pins, solver):
    return {
        "stack": stack.name, "ambient_K": stack.ambient_K, "sites": sites.tolist(),
        "dies": [d.name for d in stack.dies], "bins_yx": list(bins), "slot_s": GRID.dt, "step_s": GRID.step,
        "image_id_expected_at_launch": cost.IMAGE_ID, "ice_commit": cost.ICE_COMMIT, "planned": plan,
        "inputs_sha256": {**solver, **{p.relative_to(cost.ROOT).as_posix(): h for p, h in pins.items()}},
    }


def run(out):
    pilot, pins, stack, sites, bins, plan, workloads = load_batch()
    exe, solver_pins = pinned_solver(pilot)
    pins.update(code_pins(pilot))
    key = record_key(stack, sites, bins, plan, pins, solver_hashes(pilot))
    key["runtime"] = {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.machine()}
    pins.update(solver_pins)
    check_inputs(pins)
    dies = tuple(key["dies"])
    path = out / "record.json"
    record = json.loads(path.read_bytes()) if path.exists() else {"key": key, "units": {}, "complete": False}
    units = record["units"]
    if record["key"] != key or not units.keys() <= plan.keys():
        raise ValueError("truth resume inputs or inventory changed")
    for program, unit in units.items():
        if unit["state"] == "done":
            read_unit(out, program, plan[program], unit, sites, dies)
    if record["complete"] is True:
        if set(units) != set(plan) or any(u["state"] != "done" for u in units.values()):
            raise ValueError("truth completion marker disagrees with the units")
        return

    start = perf_counter()
    peak_so_far = record.get("peak_ram_bytes", 0)
    elapsed = record.get("wall_s", 0)
    record_path = str(path)

    def checkpoint():
        check_inputs(pins)
        record.update(wall_s=elapsed + perf_counter() - start,
                      peak_ram_bytes=max(peak_so_far, int(PEAK_FILE.read_text().strip())),
                      peak_ram_source="private cgroup v2 memory.peak, including page cache")
        manifest.write_json(record, record_path)

    checkpoint()
    for program, planned in plan.items():
        previous = units.get(program, {})
        if previous.get("state") == "done":
            continue
        unit = {"state": "running", "attempts": previous.get("attempts", 0) + 1,
                "trace_sha256": planned["trace_sha256"]}
        units[program] = unit
        checkpoint()
        slots = planned["slots"]
        print(f"{program} ({planned['split']}): {slots} slots, {slots * GRID.m} rows", flush=True)
        unit_start = perf_counter()
        with TemporaryDirectory(prefix=f".scratch-{program}-", dir=out) as scratch:
            work = Path(scratch)
            try:
                temps, stage = cost.run_resolution(work, stack, sites, workloads[program][0], bins, slots, GRID, exe)
                check_inputs(pins)
                name = f"{program}.npz"
                staged = work / name
                np.savez_compressed(staged, temperature_K=temps, time_s=GRID.row_times(slots), sites=sites,
                                    dies=np.array(dies), slot_sample_rows=GRID.sample_rows(slots))
                digest = manifest.file_sha256(staged)
                site_array(staged, digest, sites, dies, slots)
                size = staged.stat().st_size
                staged.replace(out / name)
                unit.update(stage, state="done", site_file=name, site_sha256=digest, retained_site_bytes=size)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                unit.update(state="failed", error=repr(exc), scratch_bytes_at_failure=cost.directory_bytes(work))
                print(f"{program}: {exc}", file=sys.stderr, flush=True)
        unit["elapsed_s"] = perf_counter() - unit_start
        checkpoint()
    record["complete"] = all(u["state"] == "done" for u in units.values()) and set(units) == set(plan)
    checkpoint()
    if not record["complete"]:
        raise SystemExit("some truth units failed; resume with the same inputs and output directory")


def main(out):
    import fcntl  # The owner launches this entry point in the pinned Linux image.

    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new or matching resumable truth directory")
    main(parser.parse_args().out)
