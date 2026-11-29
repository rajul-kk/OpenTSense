"""Build a duty-cycled G79 trace batch from G84 train/cal programs."""

import argparse
import json
import re
import sys
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from math import isqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from gates.g81b.windows import LEN
from gates.g84 import make_cases as g84
from opentsense import manifest
from opentsense.estimate.trace import SlotGrid
from opentsense.estimate.workload import (
    dry_programs,
    duty_cycle,
    g84_layout,
    program_trace,
    sleep_report_indices,
    timeline_counts,
    toggle_power,
)
from opentsense.power import maps

OUT = Path(__file__).resolve().parent / "traces"
OUT_TEST = Path(__file__).resolve().parent / "traces_test"
G81 = ROOT / "gates/g81b"
TIMELINES = G81 / "runs/main"
G84 = ROOT / "gates/g84"
PHASE_ROOT_SEED = 79
TEST_PHASE_ROOT_SEED = (PHASE_ROOT_SEED, 1)
# Exact bytes of G84 dry/cases.{json,npz}, corresponding to record/result.json::case_set.sha256.
# CaseSet.sha256 covers all arrays, including held-out fields. Authenticate the archive bytes
# before opening only its group and split members.
G84_CASES_JSON_SHA = "7cfeaae460fca0b0db4cf061c1328f41e0cb0889d8428bea2515212fbea34add"
G84_CASES_NPZ_SHA = "ef8d193c8107f5f77aa2e0f4650d80c70a0392522f57932ddd29362c15a3389e"


def g84_split(cases_json, cases_npz, record):
    """Authenticate the bytes that supply G84's registered program assignments."""
    if sha256(cases_json).hexdigest() != G84_CASES_JSON_SHA:
        raise ValueError("G84 split JSON differs from the pinned dry/cases.json")
    if sha256(cases_npz).hexdigest() != G84_CASES_NPZ_SHA:
        raise ValueError("G84 split archive differs from the pinned dry/cases.npz")
    data = json.loads(cases_json)
    with np.load(BytesIO(cases_npz), allow_pickle=False) as cases:
        inventory = dry_programs(data, record, cases["group"], cases["split"])
    return data, inventory


def clock_ps(testbench):
    """Read the G81b toggle's half-period and convert the pinned ns unit to ps."""
    text = testbench.read_text(encoding="utf-8")
    half_ns = re.search(r"^\s*always #([\d.]+) clk = ~clk;", text, re.MULTILINE)
    if not text.startswith("`timescale 1ns/1ps") or half_ns is None:
        raise ValueError("cannot read the G81b clock in 1 ns/1 ps units")
    full_ps = 2000 * Decimal(half_ns[1])
    if full_ps <= 0 or full_ps != int(full_ps):
        raise ValueError("need a positive whole number of picoseconds per cycle")
    return int(full_ps)


def check_idle_captures(starts, log):
    """Reject a windows list that does not identify the actual ordered harness captures."""
    captures = re.findall(r"^WINDOW (\d+) open cycle=(\d+) file=\S+$", log, re.MULTILINE)
    actual = [(int(i), int(c)) for i, c in captures]
    expected = list(enumerate(starts))
    if actual != expected or len(actual) != sum(line.startswith("WINDOW ") for line in log.splitlines()):
        raise ValueError("G81b idle WINDOW captures differ from the ordered window starts")


def idle_power(programs, inventory, inputs):
    """Get regional maps for every recorded idle window and identify the sleep references."""
    if inventory.get("idle") != "train":
        raise ValueError("the G81b idle reference must be in G84 train")
    log = TIMELINES / "idle/run.log"
    windows = TIMELINES / "windows/idle.txt"
    locations = ROOT / "gates/g72/runs/main/power/ibex_loc.csv"
    paths = [log, windows, locations, ROOT / "opentsense/power/maps.py"]
    inputs.update({p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in paths})
    starts = np.array([int(word) for word in windows.read_text(encoding="utf-8").split()], dtype=np.int64)
    capture_log = log.read_text(encoding="utf-8")
    check_idle_captures(starts, capture_log)
    markers = re.findall(r"^MARK phase=(\d+) cycle=(\d+)$", capture_log, re.MULTILINE)
    if [int(i) for i, _ in markers] != list(range(21)):
        raise ValueError("G81b idle phase markers are missing or out of order")
    indices = sleep_report_indices(starts, [int(c) for _, c in markers], LEN)
    idle = programs["idle"]
    if len(starts) != idle["windows_powered"] or len(indices) != idle["idle"]["n_sleep"]:
        raise ValueError("idle sleep coverage differs from the G81b record")
    rows = starts // LEN
    toggles = timeline_counts("idle", inventory, TIMELINES, LEN, idle["run"]["cycles"] + 1)[rows[indices]]
    box, positions = maps.read_locations(locations)
    reports = [TIMELINES / "idle/power" / f"w{i:03d}.txt" for i in range(len(starts))]
    inputs.update({p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in reports})
    regions, totals = [], []
    for path in reports:
        power, total = maps.read_power(path)
        field, _ = maps.tile_map(power, box, positions, (4, 4))
        # The separately printed per-instance rows and design total differ by up to 1.28 ppm
        # across the G81b idle reports (w028). Preserve the reported design total.
        if total is None or total <= 0 or not np.isclose(field.sum(), total, rtol=2e-6, atol=0):
            raise ValueError(f"placed idle power does not cover {path.name}'s recorded total")
        regions.append(field.ravel() * (total / field.sum()))
        totals.append(total)
    mean_sleep_W = float(np.mean(np.asarray(totals)[indices]))
    if not np.isclose(mean_sleep_W, idle["idle"]["sleep_total_W"], rtol=1e-8, atol=0):
        raise ValueError("mean sleep power differs from the G81b result")
    return np.array(regions), rows, indices, {
        "timeline": "gates/g81b/runs/main/idle/timeline.csv",
        "phase_log": log.relative_to(ROOT).as_posix(),
        "window_starts": windows.relative_to(ROOT).as_posix(),
        "placements": locations.relative_to(ROOT).as_posix(),
        "reports": [reports[i].relative_to(ROOT).as_posix() for i in indices],
        "start_cycles": starts[indices].tolist(),
        "toggle_counts": toggles.tolist(),
        "mean_opensta_total_W": mean_sleep_W,
    }


def power_stats(total):
    return {"min": float(total.min()), "mean": float(total.mean()), "max": float(total.max())}


def main(out=OUT):
    start = perf_counter()
    if out.exists():
        raise SystemExit(f"will not overwrite {out}")
    cases_file = G84 / "dry/cases.json"
    case_set = G84 / "dry/cases.npz"
    registered = G84 / "record/result.json"
    tb = G81 / "tb/ibex_tb_g81b.v"
    g81_record = G81 / "record/result.json"
    geometry = ROOT / "gates/g71/inputs/maps.npz"
    tpu_maps = ROOT / "gates/g72/runs/main/maps.npz"
    fixed = [cases_file, case_set, registered, tb, G81 / "windows.py", g81_record, geometry, tpu_maps,
             Path(g84.__file__), Path(__file__), ROOT / "opentsense/estimate/workload.py",
             ROOT / "opentsense/estimate/trace.py", ROOT / "opentsense/stack/to_3dice.py",
             ROOT / "configs/stacks/g71_3d.yaml"]
    inputs = {p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in fixed}
    record = json.loads(registered.read_bytes())
    data, inventory = g84_split(cases_file.read_bytes(), case_set.read_bytes(), record)
    if record["case_set"]["dies"] != ["top", "bot"]:
        raise ValueError("expected G84 die order: TPU top, CPU bot")

    clock = clock_ps(tb)
    programs = json.loads(g81_record.read_bytes())["programs"]
    mean_W = {p: programs[p]["dyn_W"]["mean"] for p in inventory}
    median_W = float(np.median([mean_W[p] for p, split in inventory.items() if split == "train"]))
    with np.load(geometry, allow_pickle=False) as g71, np.load(tpu_maps, allow_pickle=False) as tpu:
        active = g71["act3"].astype(bool)
        dark_W = float(g71["cpu_s0"][~active].sum())
        n_bins = isqrt(data["bins_per_die"])
        if n_bins**2 != data["bins_per_die"] or active.shape != (60, 60):
            raise ValueError("G84 needs its registered square 60-cell grid and square bin layout")
        layout = g84_layout(active, tpu["tpu_W1"], dark_W, g84.TPU_BLOCK_W, n_bins, g84.resample)

    grid = SlotGrid(0.5e-3, 0.125e-3)
    timeline_paths = [TIMELINES / name / "timeline.csv" for name in inventory]
    inputs.update({p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in timeline_paths})
    idle_W, idle_rows, sleep_indices, sleep_info = idle_power(programs, inventory, inputs)
    idle_W *= g84.CPU_BLOCK_W / median_W
    sleep_W, sleep_rows = idle_W[sleep_indices], idle_rows[sleep_indices]
    suite_median_W = float(np.median([p["dyn_W"]["mean"] for name, p in programs.items()
                                    if name != "idle_pass1" and "dyn_W" in p]))
    phase_children = np.random.SeedSequence(PHASE_ROOT_SEED).spawn(len(inventory))
    with TemporaryDirectory(prefix=".traces-", dir=out.parent) as tmp:
        batch = Path(tmp) / "batch"
        batch.mkdir()
        units = {}
        for (program, split), child in zip(inventory.items(), phase_children, strict=True):
            # G81b prints RESULT before the final nonblocking increment; timeline footer is after it.
            expected_end = programs[program]["run"]["cycles"] + 1
            toggles = timeline_counts(program, inventory, TIMELINES, LEN, expected_end)
            duration_ps = len(toggles) * LEN * clock
            seed = int(child.generate_state(1, dtype=np.uint64)[0])
            phases = duty_cycle(LEN * clock, np.random.default_rng(seed))
            block_mean_W = g84.CPU_BLOCK_W * mean_W[program] / median_W
            active_W = toggle_power(toggles, block_mean_W)
            if program == "idle":
                active_W[idle_rows] = idle_W
            trace = program_trace(active_W, sleep_W, sleep_rows, layout, grid, clock, LEN, phases)
            dropped_ps = trace.pop("dropped_ps")
            file = batch / f"{program}.npz"
            np.savez_compressed(file, **trace)
            units[program] = {
                "split": split, "file": file.name, "sha256": manifest.file_sha256(file),
                "source_windows": len(toggles), "native_duration_ps": duration_ps, "phase_seed": str(seed),
                "phase_boundaries_cycles": trace["phase_boundaries_cycles"].tolist(),
                "slots": len(trace["rail_W"]), "dropped_ps": dropped_ps, "partial_source_cycles": expected_end % LEN,
                "cpu_slot_W": power_stats(trace["rail_W"][:, 1]), "stack_slot_W": power_stats(trace["rail_W"].sum(axis=1)),
                "cpu_slot_cv": float(trace["rail_W"][:, 1].std() / trace["rail_W"][:, 1].mean()),
                "g81b_sample_mean_dynamic_W": mean_W[program], "g84_scaled_cpu_block_mean_W": block_mean_W,
                "retained_energy_J": trace["source_energy_J"].sum(axis=1).tolist(),
            }
        units["idle"]["note"] = (
            "Active replay uses the recorded OpenSTA regional power wherever there is a report. "
            "Unmeasured rows use the toggle model, which assigns zero core power to zero-toggle rows. "
            "Sleep phases reuse the same measured power for the selected source rows."
        )
        units["idle"]["opensta_source_window_rows"] = idle_rows.tolist()
        if set(units) != set(inventory):
            raise ValueError("produced program inventory differs from G84 train/cal")
        if any(manifest.file_sha256(ROOT / p) != sha for p, sha in inputs.items()):
            raise ValueError("an input changed while building the trace batch")
        report = {
            "g84_case_set_sha256": data["sha256"], "dies": ["top", "bot"], "stack": record["case_set"]["stack_id"],
            "grid_cells_yx": list(active.shape), "bins_yx": [n_bins, n_bins], "bin_order": "row-major from lower edge",
            "clock_ps": clock, "window_cycles": LEN, "slot_s": grid.dt, "phase_root_seed": PHASE_ROOT_SEED,
            "top_policy": "fixed G84 W1 at nominal block power, plus dark power",
            "cpu_policy": "G84 per-program sampled dynamic mean and full-timeline regional toggles; train-only median",
            "time_policy": "alternate active and sleep, starting active, uniform 2?50 ms rounded to full windows; "
                           "at least 200 ms before trimming; keep thermal state continuous",
            "sleep_policy": "cycle the ten recorded OpenSTA sleep maps in order; scale their total and regions "
                            "by the same train-median factor as active power; add the same per-die dark power",
            "sleep_reference": sleep_info,
            "tail_policy": "drop source footer and final fractional filter slot",
            "source_indices": "[source_first, source_stop) indexes virtual windows overlapping a retained slot. "
                              "source_window_rows indexes the program's G81b timeline, or idle's when "
                              "source_window_sleep is true. Arrays include the dropped tail for phase provenance.",
            "train_median_W": median_W, "g84_suite_median_W": suite_median_W,
            "dark_W_per_die": dark_W, "programs": units, "inputs_sha256": inputs,
            "build_wall_s": perf_counter() - start, "peak_working_set_bytes": psutil.Process().memory_info().peak_wset,
            "complete": True,
        }
        (batch / "manifest.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        batch.rename(out)
    print(f"{len(units)} traces in {report['build_wall_s']:.3f} s, peak {report['peak_working_set_bytes']:,} B")


def _test_timeline_counts(program, test_inventory, run, window_cycles, expected_end_cycle):
    """Open an authorised G84 test timeline with the exact validation of workload.timeline_counts."""
    if test_inventory.get(program) != "test":
        raise ValueError(f"{program!r} is outside G84 test")
    n_windows = expected_end_cycle // window_cycles
    rows = np.loadtxt(run / program / "timeline.csv", delimiter=",", dtype=np.int64, ndmin=2)
    if (n_windows < 1 or rows.shape != (n_windows + 1, 17)
            or not np.array_equal(rows[:-1, 0], window_cycles * np.arange(1, n_windows + 1))
            or rows[-1, 0] != -expected_end_cycle or np.any(rows[:, 1:] < 0)):
        raise ValueError(f"{program}: timeline does not match the recorded full windows and partial footer")
    return rows[:-1, 1:]


def build_test_traces(out=OUT_TEST):
    """Build the 4 G84 test-program duty-cycled traces into a separate directory using train-only median and sleep."""
    start = perf_counter()
    out = Path(out)
    if out.exists():
        raise SystemExit(f"will not overwrite {out}")
    if out.resolve() == OUT.resolve():
        raise ValueError("test traces must be written to a separate directory, never gates/g79/dry/traces")
    cases_file = G84 / "dry/cases.json"
    case_set = G84 / "dry/cases.npz"
    registered = G84 / "record/result.json"
    tb = G81 / "tb/ibex_tb_g81b.v"
    g81_record = G81 / "record/result.json"
    geometry = ROOT / "gates/g71/inputs/maps.npz"
    tpu_maps = ROOT / "gates/g72/runs/main/maps.npz"
    fixed = [cases_file, case_set, registered, tb, G81 / "windows.py", g81_record, geometry, tpu_maps,
             Path(g84.__file__), Path(__file__), ROOT / "opentsense/estimate/workload.py",
             ROOT / "opentsense/estimate/trace.py", ROOT / "opentsense/stack/to_3dice.py",
             ROOT / "configs/stacks/g71_3d.yaml"]
    inputs = {p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in fixed}
    record = json.loads(registered.read_bytes())
    data, dry_inventory = g84_split(cases_file.read_bytes(), case_set.read_bytes(), record)
    if record["case_set"]["dies"] != ["top", "bot"]:
        raise ValueError("expected G84 die order: TPU top, CPU bot")
    test_names = data["programs_by_split"]["test"]
    test_inventory = {name: "test" for name in test_names}
    if not test_inventory or set(test_inventory) & set(dry_inventory):
        raise ValueError("G84 test split is empty or overlaps train/cal")

    clock = clock_ps(tb)
    programs = json.loads(g81_record.read_bytes())["programs"]
    # Reuse the exact train-only median and idle sleep maps from G84 train (no test information in scaling).
    train_mean_W = {p: programs[p]["dyn_W"]["mean"] for p, split in dry_inventory.items() if split == "train"}
    median_W = float(np.median(list(train_mean_W.values())))
    test_mean_W = {p: programs[p]["dyn_W"]["mean"] for p in test_inventory}
    with np.load(geometry, allow_pickle=False) as g71, np.load(tpu_maps, allow_pickle=False) as tpu:
        active = g71["act3"].astype(bool)
        dark_W = float(g71["cpu_s0"][~active].sum())
        n_bins = isqrt(data["bins_per_die"])
        if n_bins**2 != data["bins_per_die"] or active.shape != (60, 60):
            raise ValueError("G84 needs its registered square 60-cell grid and square bin layout")
        layout = g84_layout(active, tpu["tpu_W1"], dark_W, g84.TPU_BLOCK_W, n_bins, g84.resample)

    grid = SlotGrid(0.5e-3, 0.125e-3)
    timeline_paths = [TIMELINES / name / "timeline.csv" for name in test_inventory] + [TIMELINES / "idle/timeline.csv"]
    inputs.update({p.relative_to(ROOT).as_posix(): manifest.file_sha256(p) for p in timeline_paths})
    idle_W, idle_rows, sleep_indices, sleep_info = idle_power(programs, dry_inventory, inputs)
    idle_W *= g84.CPU_BLOCK_W / median_W
    sleep_W, sleep_rows = idle_W[sleep_indices], idle_rows[sleep_indices]
    suite_median_W = float(np.median([p["dyn_W"]["mean"] for name, p in programs.items()
                                    if name != "idle_pass1" and "dyn_W" in p]))
    phase_children = np.random.SeedSequence(list(TEST_PHASE_ROOT_SEED)).spawn(len(test_inventory))
    with TemporaryDirectory(prefix=".traces-test-", dir=out.parent) as tmp:
        batch = Path(tmp) / "batch"
        batch.mkdir()
        units = {}
        for (program, split), child in zip(test_inventory.items(), phase_children, strict=True):
            expected_end = programs[program]["run"]["cycles"] + 1
            toggles = _test_timeline_counts(program, test_inventory, TIMELINES, LEN, expected_end)
            duration_ps = len(toggles) * LEN * clock
            seed = int(child.generate_state(1, dtype=np.uint64)[0])
            phases = duty_cycle(LEN * clock, np.random.default_rng(seed))
            block_mean_W = g84.CPU_BLOCK_W * test_mean_W[program] / median_W
            active_W = toggle_power(toggles, block_mean_W)
            trace = program_trace(active_W, sleep_W, sleep_rows, layout, grid, clock, LEN, phases)
            dropped_ps = trace.pop("dropped_ps")
            file = batch / f"{program}.npz"
            np.savez_compressed(file, **trace)
            units[program] = {
                "split": split, "file": file.name, "sha256": manifest.file_sha256(file),
                "source_windows": len(toggles), "native_duration_ps": duration_ps, "phase_seed": str(seed),
                "phase_boundaries_cycles": trace["phase_boundaries_cycles"].tolist(),
                "slots": len(trace["rail_W"]), "dropped_ps": dropped_ps, "partial_source_cycles": expected_end % LEN,
                "cpu_slot_W": power_stats(trace["rail_W"][:, 1]), "stack_slot_W": power_stats(trace["rail_W"].sum(axis=1)),
                "cpu_slot_cv": float(trace["rail_W"][:, 1].std() / trace["rail_W"][:, 1].mean()),
                "g81b_sample_mean_dynamic_W": test_mean_W[program], "g84_scaled_cpu_block_mean_W": block_mean_W,
                "retained_energy_J": trace["source_energy_J"].sum(axis=1).tolist(),
            }
        if set(units) != set(test_inventory):
            raise ValueError("produced program inventory differs from G84 test")
        if any(manifest.file_sha256(ROOT / p) != sha for p, sha in inputs.items()):
            raise ValueError("an input changed while building the test trace batch")
        report = {
            "g84_case_set_sha256": data["sha256"], "dies": ["top", "bot"], "stack": record["case_set"]["stack_id"],
            "grid_cells_yx": list(active.shape), "bins_yx": [n_bins, n_bins], "bin_order": "row-major from lower edge",
            "clock_ps": clock, "window_cycles": LEN, "slot_s": grid.dt, "phase_root_seed": list(TEST_PHASE_ROOT_SEED),
            "split": "test",
            "top_policy": "fixed G84 W1 at nominal block power, plus dark power",
            "cpu_policy": "G84 per-program sampled dynamic mean and full-timeline regional toggles; train-only median",
            "time_policy": "alternate active and sleep, starting active, uniform 2-50 ms rounded to full windows; "
                           "at least 200 ms before trimming; keep thermal state continuous",
            "sleep_policy": "cycle the ten recorded OpenSTA sleep maps in order; scale their total and regions "
                            "by the same train-median factor as active power; add the same per-die dark power",
            "sleep_reference": sleep_info,
            "tail_policy": "drop source footer and final fractional filter slot",
            "source_indices": "[source_first, source_stop) indexes virtual windows overlapping a retained slot. "
                              "source_window_rows indexes the program's G81b timeline, or idle's when "
                              "source_window_sleep is true. Arrays include the dropped tail for phase provenance.",
            "train_median_W": median_W, "g84_suite_median_W": suite_median_W,
            "dark_W_per_die": dark_W, "programs": units, "inputs_sha256": inputs,
            "build_wall_s": perf_counter() - start, "peak_working_set_bytes": psutil.Process().memory_info().peak_wset,
            "complete": True,
        }
        (batch / "manifest.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        batch.rename(out)
    print(f"{len(units)} test traces built in {report['build_wall_s']:.3f} s, peak {report['peak_working_set_bytes']:,} B")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--test", action="store_true", help="build the 4 G84 test traces into gates/g79/dry/traces_test")
    ap.add_argument("--out", type=Path, default=None, help="override output directory")
    cli = ap.parse_args()
    if cli.test:
        build_test_traces(OUT_TEST if cli.out is None else cli.out)
    else:
        main(OUT if cli.out is None else cli.out)
