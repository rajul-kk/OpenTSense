"""G79 cost pilot on one calibration trace. Run in a fresh G94 image container.

Use G94's 3D-ICE deck, emulator command and full Tmap parser in explicit
stages because run_3dice combines them. The streamed reader is checked against
that parser on the same files. A10 sizes/timings, A15 exact reduction check,
A20 retained site traces, A23 row-end alignment.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from opentsense import manifest
from opentsense.estimate.trace import SlotGrid, gather_sites, read_tmap_sites
from opentsense.estimate.workload import dry_programs
from opentsense.stack import model, to_3dice
from opentsense.thermal.run import ICE_EXE

STACK = ROOT / "configs/stacks/g71_3d.yaml"
G84 = ROOT / "gates/g84"
TRACES = Path(__file__).resolve().parent / "traces"
SLOT_S = 0.5e-3
STEPS_S = (0.125e-3, 0.0625e-3)
EARLY_S = 5e-3
# Observed G94 image ID (README); use this ID in docker run. The source pin is in G94's record/manifest.json.
IMAGE_ID = "sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8"
ICE_COMMIT = "4953952a1ef6d38807ff307212a6f15e5b2ef935"
TIMEOUT_S = 1800  # per resolution, headroom above the G94 row-count extrapolation


def load_calibration():
    """Open one cal trace, its authenticating inputs, and only G84's shared site metadata."""
    src = (TRACES / "manifest.json", G84 / "dry/cases.json", G84 / "dry/cases.npz", G84 / "record/result.json")
    blobs = {p: p.read_bytes() for p in src}
    hashes = {p: sha256(data).hexdigest() for p, data in blobs.items()}
    index, cases_json, cases_npz, result_json = (blobs[p] for p in src)
    batch = json.loads(index)
    if any(hashes[p] != batch["inputs_sha256"][p.relative_to(ROOT).as_posix()] for p in src[1:]):
        raise ValueError("G84 split or site inputs changed since the trace batch")
    cases = json.loads(cases_json)
    with np.load(BytesIO(cases_npz), allow_pickle=False) as archive:
        split = dry_programs(cases, json.loads(result_json), archive["group"], archive["split"])
        sites = archive["sensors"]
        site_dies = tuple(archive["dies"])
        site_stack = archive["stack_id"].item()
    if (batch["complete"] is not True or batch["g84_case_set_sha256"] != cases["sha256"]
            or set(batch["programs"]) != set(split)
            or any(u["split"] != split[name] for name, u in batch["programs"].items())):
        raise ValueError("trace manifest does not match the completed G84 train/cal inventory")
    program, unit = min(((p, u) for p, u in batch["programs"].items() if split[p] == "cal"),
                        key=lambda item: (item[1]["slots"], item[0]))
    trace_path = TRACES / f"{program}.npz"
    n_slots = unit["slots"]
    hashes[STACK] = manifest.file_sha256(STACK)
    stack = model.load(STACK)
    dies = tuple(d.name for d in stack.dies)
    nx, ny = stack.grid
    by, bx = batch["bins_yx"]
    trace_bytes = trace_path.read_bytes()
    hashes[trace_path] = sha256(trace_bytes).hexdigest()
    if (type(n_slots) is not int or n_slots <= round(EARLY_S / SLOT_S)
            or unit["file"] != trace_path.name or hashes[trace_path] != unit["sha256"]
            or hashes[STACK] != batch["inputs_sha256"][STACK.relative_to(ROOT).as_posix()]
            or batch["stack"] != stack.name or site_stack != stack.name or tuple(batch["dies"]) != dies
            or site_dies != dies or batch["grid_cells_yx"] != [ny, nx]
            or batch["slot_s"] != SLOT_S or batch["bin_order"] != "row-major from lower edge"
            or not (by > 0 and bx > 0 and ny % by == nx % bx == 0)):
        raise ValueError("selected trace, stack or sites differ from the G79 manifest")
    # Validate the shared site IDs before paying for any solver rows.
    gather_sites({d: np.zeros((1, ny, nx)) for d in dies}, dies, sites)
    with np.load(BytesIO(trace_bytes), allow_pickle=False) as archive:
        if not np.array_equal(archive["slot_end_s"], SlotGrid(SLOT_S, STEPS_S[0]).sample_times(n_slots)):
            raise ValueError("workload times differ from the planned slot ends")
        power = {d: archive[f"{d}_W"] for d in dies}
        totals = archive["rail_W"]
    if (any(a.shape != (n_slots, by * bx) or not np.all(np.isfinite(a) & (a >= 0)) for a in power.values())
            or totals.shape != (n_slots, len(dies))
            or not np.allclose(totals, np.column_stack([power[d].sum(axis=1) for d in dies]), rtol=2e-15, atol=0)):
        raise ValueError("workload power bins or rail totals do not match the planned trace")
    return program, stack, sites, power, (by, bx), n_slots, hashes


def mapped_power(power, bins_yx, grid_xy, rows_per_slot):
    """Use G84's bin operator: share each bin's watts uniformly over its cells."""
    by, bx = bins_yx
    nx, ny = grid_xy
    hy, hx = ny // by, nx // bx
    return {d: (a.reshape(-1, by, bx) / (hy * hx)).repeat(hy, axis=1).repeat(hx, axis=2).repeat(rows_per_slot, axis=0)
            for d, a in power.items()}


def directory_bytes(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def read_both(work, stack, sites, n_rows):
    """A15: stream the sites first (the batch's own read), then compare exactly against G94's full-field parser."""
    nx, ny = stack.grid
    dies = tuple(d.name for d in stack.dies)
    paths = {die: work / f"tmap_{die}.txt" for die in dies}
    start = perf_counter()
    streamed = np.empty((n_rows, len(sites)))
    for i, die in enumerate(dies):
        mask = sites[:, 0] == i
        streamed[:, mask] = read_tmap_sites(paths[die], (ny, nx), sites[mask, 1:], n_rows)
    stream_s = perf_counter() - start
    start = perf_counter()
    fields = {d: to_3dice.read_tmaps(p, ny, nx) for d, p in paths.items()}
    counts = {d: len(a) for d, a in fields.items()}
    if any(n != n_rows for n in counts.values()):
        raise ValueError(f"3D-ICE wrote {counts} maps, expected {n_rows} on every die")
    if any(not np.isfinite(a).all() for a in fields.values()):
        raise ValueError("3D-ICE full fields contain non-finite temperatures")
    oracle = gather_sites(fields, dies, sites)
    del fields
    if not np.array_equal(oracle, streamed):
        raise ValueError("streamed sites differ from the full-field readback")
    return streamed, counts, {"site_stream_first_read_s": stream_s,
                              "full_field_check_second_read_s": perf_counter() - start}


def run_resolution(work, stack, sites, power, bins_yx, n_slots, grid, executable):
    """One solver call with G94's repeated row powers and (step, step) transient setting."""
    start = perf_counter()
    stk = Path(to_3dice.write(stack, mapped_power(power, bins_yx, stack.grid, grid.m), work,
                              transient=(grid.step, grid.step)))
    converted = perf_counter()
    conversion_bytes = directory_bytes(work)
    solve_start = perf_counter()
    proc = subprocess.run([str(executable), stk.name], cwd=work, capture_output=True, text=True, timeout=TIMEOUT_S,
                          check=False)
    solved = perf_counter()
    n_rows = n_slots * grid.m
    # The emulator can exit zero after a solver error. Require the positive progress and full outputs.
    slots = list(map(int, re.findall(r"^Time slot (\d+):", proc.stderr, re.MULTILINE)))
    if (proc.returncode or slots != list(range(1, n_rows + 1))
            or not re.search(r"^Emulation took \d+\.\d+ sec$", proc.stdout, re.MULTILINE)):
        raise RuntimeError(f"3D-ICE rc={proc.returncode}, {len(slots)} progress rows expected {n_rows}: "
                           f"{proc.stdout[-500:]} {proc.stderr[-500:]}")
    temps, counts, read_times = read_both(work, stack, sites, n_rows)
    parsed = perf_counter()
    return temps, {"step_s": grid.step, "planned_rows": n_rows, "observed_rows_by_die": counts,
                   "conversion_s": converted - start, "solve_s": solved - solve_start, "parse_s": parsed - solved, **read_times,
                   "scratch_after_conversion_bytes": conversion_bytes, "scratch_peak_bytes": directory_bytes(work),
                   "site_reduction_exact": True,
                   "solver_peak_rss": re.findall(r"^Peak memory usage: (.+)$", proc.stdout, re.MULTILINE)}


def step_difference(coarse, fine, coarse_grid, fine_grid):
    """Compare raw site temperatures only at the common coarse row ends, including t = 5 ms in early."""
    ratio = fine_grid.m // coarse_grid.m
    delta = coarse - fine[ratio - 1::ratio]
    cut = round(EARLY_S / coarse_grid.step)
    return {label: {"rows": len(values), "rms_K": np.sqrt(np.mean(values ** 2, axis=0)).tolist(),
                    "max_abs_K": np.max(np.abs(values), axis=0).tolist()}
            for label, values in (("first_5ms", delta[:cut]), ("after_5ms", delta[cut:]))}


def main(out):
    start = perf_counter()
    program, stack, sites, power, bins, n_slots, hashes = load_calibration()
    peak = Path("/sys/fs/cgroup/memory.peak")  # cgroup v2 private namespace only; a v1 root file can be an ancestor
    pin = Path("/opt/3d-ice/COMMIT")
    exe = shutil.which(ICE_EXE)
    if not peak.is_file() or exe is None or not pin.is_file() or pin.read_text().strip() != ICE_COMMIT:
        raise RuntimeError("use a fresh container from the pinned G94 image with cgroup peak RAM available")
    exe = Path(exe).resolve()
    if exe != (pin.parent / "bin/3D-ICE-Emulator").resolve():
        raise RuntimeError("3D-ICE executable does not resolve to the pinned image binary")
    code = (Path(__file__).resolve(), ROOT / "opentsense/estimate/workload.py", ROOT / "opentsense/estimate/trace.py",
            ROOT / "opentsense/stack/to_3dice.py", ROOT / "opentsense/stack/model.py", ROOT / "opentsense/thermal/run.py")
    hashes.update({p: manifest.file_sha256(p) for p in (*code, pin, exe)})
    out.mkdir(parents=True)  # each attempt gets its own directory
    grids = [SlotGrid(SLOT_S, step) for step in STEPS_S]
    readings, stages = [], []
    record_path = str(out / "record.json")
    record = {"program": program, "split": "cal", "stack": stack.name, "slot_s": SLOT_S, "slots": n_slots,
              "site_order": "G84 site IDs, absolute K, no sensor lag", "power_lift": "uniform W within each G84 bin",
              "expected_image_id": IMAGE_ID, "ice_commit": ICE_COMMIT,
              "inputs_sha256": {p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.as_posix(): h
                                for p, h in hashes.items()},
              "stages": stages, "complete": False,
              "peak_ram_source": f"fresh container cgroup, includes solver, Python and file cache: {peak}"}
    manifest.write_json(record, record_path)
    for grid in grids:
        print(f"{program}: {n_slots * grid.m} rows at {grid.step * 1e3:g} ms", flush=True)
        stage_start = perf_counter()
        with TemporaryDirectory(prefix="scratch-", dir=out) as scratch:
            try:
                temps, stage = run_resolution(Path(scratch), stack, sites, power, bins, n_slots, grid, exe)
            except Exception as exc:  # keep the cost evidence of a failed resolution, then fail the run
                stages.append({"step_s": grid.step, "failed": repr(exc)[-2000:],
                               "elapsed_s": perf_counter() - stage_start, "scratch_bytes": directory_bytes(Path(scratch))})
                record.update(wall_s=perf_counter() - start, peak_ram_bytes=int(peak.read_text().strip()))
                manifest.write_json(record, record_path)
                raise
        archive = out / f"sites_{round(grid.step * 1e9)}ns.npz"
        np.savez_compressed(archive, temperature_K=temps, time_s=grid.row_times(n_slots), sites=sites,
                            dies=np.array([d.name for d in stack.dies]), slot_sample_rows=grid.sample_rows(n_slots))
        stage.update(site_file=archive.name, site_sha256=manifest.file_sha256(archive),
                     retained_site_bytes=archive.stat().st_size)
        if any(manifest.file_sha256(p) != h for p, h in hashes.items()):
            raise ValueError("cost probe inputs changed during the solve")
        readings.append(temps)
        stages.append(stage)
        record.update(wall_s=perf_counter() - start, peak_ram_bytes=int(peak.read_text().strip()),
                      scratch_peak_bytes=max(s["scratch_peak_bytes"] for s in stages),
                      retained_site_bytes=sum(s["retained_site_bytes"] for s in stages))
        manifest.write_json(record, record_path)
    record.update(site_difference=step_difference(*readings, *grids), complete=True)
    manifest.write_json(record, record_path)



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new output directory")
    main(parser.parse_args().out)
