"""G79 warm-start pilot on depthconv, in the pinned G94 image.

Run two uninterrupted workload decks and an independent steady deck at the
same train-mean power. Compare raw, unlagged site temperatures in G84 order.
"""

import argparse
import json
import platform
import re
import subprocess
import sys
from functools import partial
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from gates.g79.dry import cost, truth
from opentsense import manifest
from opentsense.estimate.trace import gather_sites
from opentsense.stack import to_3dice

PROGRAM = "depthconv"
PREFIX_SLOTS = (620, 800)
PREAMBLE_SLOTS = {"310ms": PREFIX_SLOTS[0], "400ms": PREFIX_SLOTS[1]}
LIMIT_K = 0.05
MEMORY_CURRENT = truth.PEAK_FILE.with_name("memory.current")


def train_mean(plan, workloads):
    train = [p for p, unit in plan.items() if unit["split"] == "train"]
    slots = sum(plan[p]["slots"] for p in train)
    if slots <= 0:
        raise ValueError("train mean needs at least one train slot")
    return {die: sum(workloads[p][0][die].sum(axis=0) for p in train) / slots
            for die in workloads[train[0]][0]}


def prepend(power, mean, preamble_slots):
    """Each prefix slot supplies the full train-mean bin map. The workload follows unchanged."""
    return {die: np.concatenate([np.repeat(mean[die][None, :], preamble_slots, axis=0), bins])
            for die, bins in power.items()}


def compare(short, long, steady, workload_slots, *, prefixes=PREFIX_SLOTS):
    """Compare identical row ends relative to the handoff, before any sensor lag."""
    n_sites = len(steady)
    n_work = workload_slots * truth.GRID.m
    short_end, long_end = (n * truth.GRID.m for n in prefixes)
    if (n_work < 1 or not 0 < short_end < long_end or not n_sites or steady.shape != (n_sites,)
            or short.shape != (short_end + n_work, n_sites) or long.shape != (long_end + n_work, n_sites)
            or not all(np.isfinite(x).all() for x in (short, long, steady))):
        raise ValueError("preamble or workload site rows do not match the pilot plan")
    handoff_delta = np.stack([short[short_end - 1] - steady, long[long_end - 1] - steady])
    # Normalize subtraction roundoff so a printed 0.050 K difference fails the strict limit.
    handoff_max = round(float(np.abs(handoff_delta).max()), 12)
    per_site = np.abs(short[short_end:] - long[long_end:]).max(axis=0)
    trace_max = round(float(per_site.max()), 12)
    return {
        "handoff_row_zero_based": [short_end - 1, long_end - 1],
        "first_workload_row_zero_based": [short_end, long_end],
        "workload_rows": n_work,
        "handoff_minus_steady_K": handoff_delta.tolist(),
        "max_abs_handoff_minus_steady_K": handoff_max,
        "workload_max_abs_difference_by_site_K": per_site.tolist(),
        "workload_max_abs_difference_K": trace_max,
        "handoff_pass": handoff_max < LIMIT_K,
        "workload_insensitive": trace_max < LIMIT_K,
        "limit_K_strict": LIMIT_K,
        "pass": max(handoff_max, trace_max) < LIMIT_K,
    }


def run_steady(stack, sites, mean, bins, executable, work):
    """Use the existing steady writer with one lifted map per die and one final Tmap."""
    start = perf_counter()
    fields = cost.mapped_power({d: v[None, :] for d, v in mean.items()}, bins, stack.grid, 1)
    stk = Path(to_3dice.write(stack, {d: a[0] for d, a in fields.items()}, work))
    converted = perf_counter()
    proc = subprocess.run([str(executable), stk.name], cwd=work, capture_output=True, text=True,
                          timeout=cost.TIMEOUT_S, check=False)
    solved = perf_counter()
    # Pinned emulator emits a final Tmap after a solver error too. Require its solve
    # and completion messages and reject the linear-solve / missing-source errors.
    if (proc.returncode or not re.search(r"^Solve took \d+\.\d+ sec$", proc.stdout, re.MULTILINE)
            or not re.search(r"^Emulation took \d+\.\d+ sec$", proc.stdout, re.MULTILINE)
            or re.search(r"error|no power trace", proc.stderr, re.IGNORECASE)):
        raise RuntimeError(f"3D-ICE steady rc={proc.returncode}: {proc.stdout[-500:]} {proc.stderr[-500:]}")
    nx, ny = stack.grid
    dies = tuple(mean)
    maps = {d: to_3dice.read_tmaps(work / f"tmap_{d}.txt", ny, nx) for d in dies}
    counts = {d: len(a) for d, a in maps.items()}
    if any(n != 1 for n in counts.values()) or not all(np.isfinite(a).all() for a in maps.values()):
        raise ValueError(f"steady solve must produce one finite map per die, got {counts}")
    temps = gather_sites(maps, dies, sites)
    return temps, {"planned_rows": 1, "observed_rows_by_die": counts, "conversion_s": converted - start,
                   "solve_s": solved - converted, "parse_s": perf_counter() - solved,
                   "solver_peak_rss": re.findall(r"^Peak memory usage: (.+)$", proc.stdout, re.MULTILINE),
                   "scratch_peak_bytes": cost.directory_bytes(work)}


def check_rows(temps, stage, rows, dies, sites):
    if (temps.shape != (rows, len(sites)) or not np.isfinite(temps).all()
            or stage["planned_rows"] != rows or stage["observed_rows_by_die"] != dict.fromkeys(dies, rows)):
        raise ValueError(f"site array or emulator row counts differ from the planned {rows} rows")


def peak_sample(stop, values, errors):
    """Sample memory.current. memory.peak is retained separately as the container high-water mark."""
    try:
        while True:
            values.append(int(MEMORY_CURRENT.read_text(encoding="ascii")))
            if stop.is_set():
                break
            stop.wait(0.25)
    except (OSError, ValueError) as exc:
        errors.append(repr(exc))


def run_unit(file, unit, execute, checkpoint, *, rows, sites, dies, pins):
    """Commit cost and diagnostics before a scratch tree can be cleaned on failure."""
    start = perf_counter()
    with TemporaryDirectory(prefix=f".scratch-{file.stem}-", dir=file.parent) as scratch:
        work = Path(scratch)
        stop, samples, errors = Event(), [], []
        monitor = Thread(target=peak_sample, args=(stop, samples, errors))
        monitor.start()
        try:
            temps, stage = execute(work)
            unit.update(stage)
            check_rows(temps, stage, rows, dies, sites)
            truth.check_inputs(pins)
            staged = work / file.name
            np.save(staged, temps, allow_pickle=False)
            digest = manifest.file_sha256(staged)
            staged.replace(file)
            unit.update(state="done", sites_file=file.name, sites_sha256=digest)
        except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            unit.update(state="failed", error=repr(exc), scratch_bytes_at_failure=cost.directory_bytes(work))
            raise
        finally:
            stop.set()
            monitor.join()
            unit.update(wall_s=perf_counter() - start, sampled_run_cgroup_peak_bytes=max(samples, default=None),
                        memory_sampling_errors=errors,
                        container_peak_bytes_to_here=int(truth.PEAK_FILE.read_text(encoding="ascii")))
            checkpoint()
    return temps


def run_transient(stack, sites, mean, bins, executable, power, slots, prefix, work):
    extended = prepend(power, mean, prefix)
    return cost.run_resolution(work, stack, sites, extended, bins, prefix + slots, truth.GRID, executable)


def run(out):
    pilot, pins, stack, sites, bins, plan, workloads = truth.load_batch()
    if plan[PROGRAM]["split"] != "cal" or pilot["program"] != PROGRAM or pilot["complete"] is not True:
        raise ValueError("expected depthconv calibration truth and a completed cost pilot")
    pins.update(truth.code_pins(pilot))
    this = Path(__file__).resolve()
    pins[this] = manifest.file_sha256(this)
    exe, solver_pins = truth.pinned_solver(pilot)
    if not MEMORY_CURRENT.is_file():
        raise RuntimeError("use the private cgroup v2 from the pinned truth launch")
    slots = plan[PROGRAM]["slots"]
    mean = train_mean(plan, workloads)
    dies = tuple(mean)
    row_plan = {"steady": 1, **{n: (p + slots) * truth.GRID.m for n, p in PREAMBLE_SLOTS.items()}}
    key = truth.record_key(stack, sites, bins, {PROGRAM: plan[PROGRAM]}, pins, truth.solver_hashes(pilot))
    pins.update(solver_pins)
    truth.check_inputs(pins)
    key.update(preamble_slots=PREAMBLE_SLOTS, row_plan=row_plan, limit_K_strict=LIMIT_K,
               train_mean_W_per_bin={d: v.tolist() for d, v in mean.items()},
               comparison="Raw row-end site temperatures in K, before sensor lag",
               memory_measurement="memory.current sampled every 0.25 s per run; memory.peak cumulative per container",
               runtime={"python": platform.python_version(), "numpy": np.__version__,
                        "platform": platform.machine()})
    path = out / "record.json"
    record = json.loads(path.read_bytes()) if path.exists() else {"key": key, "runs": {}, "complete": False}
    units = record["runs"]
    if record["key"] != key or not units.keys() <= row_plan.keys():
        raise ValueError("pilot resume inputs or run plan changed")

    def checkpoint():
        manifest.write_json(record, str(path))

    temperatures = {}
    for name, rows in row_plan.items():
        file = out / f"{name}.npy"
        attempts = units.setdefault(name, [])
        if attempts and attempts[-1]["state"] == "done":
            unit = attempts[-1]
            if unit["sites_file"] != file.name:
                raise ValueError(f"{name}: saved site filename differs from the run plan")
            data = truth.read_pinned(file, unit["sites_sha256"])
            temps = np.load(BytesIO(data), allow_pickle=False)
            check_rows(temps, unit, rows, dies, sites)
            temperatures[name] = temps
            continue
        if record["complete"] is True:
            raise ValueError("pilot completion marker disagrees with the saved runs")
        unit = {"state": "running"}
        attempts.append(unit)
        checkpoint()

        if name == "steady":
            execute = partial(run_steady, stack, sites, mean, bins, exe)
        else:
            execute = partial(run_transient, stack, sites, mean, bins, exe, workloads[PROGRAM][0],
                              slots, PREAMBLE_SLOTS[name])
        print(f"{name}: {rows} planned maps per die", flush=True)
        temperatures[name] = run_unit(file, unit, execute, checkpoint, rows=rows, sites=sites, dies=dies, pins=pins)

    truth.check_inputs(pins)
    result = compare(temperatures["310ms"], temperatures["400ms"], temperatures["steady"][0], slots)
    if record["complete"] is True:
        if record.get("comparison") != result:
            raise ValueError("completed comparison differs from the saved site arrays")
    else:
        record.update(complete=True, comparison=result)
        checkpoint()
    print(json.dumps(result, indent=2), flush=True)
    return result["pass"]


def main(out):
    import fcntl

    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new or matching resumable preamble pilot directory")
    raise SystemExit(0 if main(parser.parse_args().out) else 1)
