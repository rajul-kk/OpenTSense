"""Causal G79 workload traces on G84's power grid (seconds, W/bin, and J)."""

from dataclasses import dataclass
from itertools import pairwise
from operator import index

import numpy as np

from .trace import slot_power

PS_PER_S = 10**12
DRY_SPLITS = ("train", "cal")


def dry_programs(cases, recorded, groups, split_labels):
    """Return the registered train/cal inventory before opening any timeline."""
    sha = cases["sha256"]
    if sha != recorded["case_set"]["sha256"]:
        raise ValueError("G84 case-set fingerprint mismatch")
    splits = cases["programs_by_split"]
    if set(splits) != {*DRY_SPLITS, "test"} or any(not v for v in splits.values()):
        raise ValueError("need the three nonempty G84 program splits")
    names = [name for group in splits.values() for name in group]
    if len(names) != len(set(names)) or any(
        not isinstance(name, str) or not name.isascii() or not name or not name.replace("-", "").isalnum()
        for name in names
    ):
        raise ValueError("G84 program names must be unique and safe to use as file names")
    if groups.shape != split_labels.shape or set(split_labels) != set(splits) or any(
        set(groups[split_labels == split]) != set(splits[split]) for split in splits
    ):
        raise ValueError("G84 program inventory differs from case-set split labels")
    return {name: split for split in DRY_SPLITS for name in splits[split]}


def timeline_counts(program, inventory, run, window_cycles, expected_end_cycle):
    """Open an authorised timeline and return its full contiguous 4 x 4 toggle rows."""
    if inventory.get(program) not in DRY_SPLITS:
        raise ValueError(f"{program!r} is outside G84 train/cal")
    n_windows = expected_end_cycle // window_cycles
    rows = np.loadtxt(run / program / "timeline.csv", delimiter=",", dtype=np.int64, ndmin=2)
    if (n_windows < 1 or rows.shape != (n_windows + 1, 17)
            or not np.array_equal(rows[:-1, 0], window_cycles * np.arange(1, n_windows + 1))
            or rows[-1, 0] != -expected_end_cycle or np.any(rows[:, 1:] < 0)):
        raise ValueError(f"{program}: timeline does not match the recorded full windows and partial footer")
    return rows[:-1, 1:]


@dataclass(frozen=True)
class PowerLayout:
    """G84 die/row/column mapping. resample is G84's area-sum map reducer."""

    dark_W: np.ndarray
    cpu_regions: np.ndarray
    top_W: np.ndarray


def g84_layout(active, w1, dark_W, top_block_W, n_bins, resample):
    """Precompute the bin contribution of a watt in each G81b region, plus dark and W1 power."""
    active = np.asarray(active, dtype=bool)
    if active.ndim != 2 or not active.any() or active.all() or active.shape[0] != active.shape[1]:
        raise ValueError("expected G84's square grid with active and dark cells")
    lo = np.argwhere(active).min(axis=0)
    hi = np.argwhere(active).max(axis=0) + 1
    width = int(hi[0] - lo[0])
    r0, c0 = lo
    r1, c1 = hi
    if (width != c1 - c0 or width % 4 or active.sum() != width**2
            or n_bins < 1 or len(active) % n_bins):
        raise ValueError("the active block and bins must tile G84's grid")
    area = (width // 4) ** 2
    dark = np.where(active, 0.0, dark_W / (~active).sum())
    top = dark.copy()
    tpu = resample(w1, width)
    top[r0:r1, c0:c1] += top_block_W * tpu / tpu.sum()
    regions = []
    for unit in np.eye(16).reshape(16, 4, 4):
        cell = np.zeros(active.shape)
        cell[r0:r1, c0:c1] = np.repeat(np.repeat(unit, width // 4, axis=0), width // 4, axis=1) / area
        regions.append(resample(cell, n_bins).ravel())
    return PowerLayout(resample(dark, n_bins).ravel(), np.array(regions), resample(top, n_bins).ravel())


def sleep_report_indices(starts, phase_cycles, window_cycles):
    """Report indices wholly inside odd idle phases, as in G81b's evaluator."""
    starts = np.asarray(starts)
    boundaries = np.asarray(phase_cycles)
    if (starts.ndim != 1 or not len(starts) or starts.dtype.kind not in "iu" or np.any(starts < 0)
            or np.any(np.diff(starts) < window_cycles) or np.any(starts % window_cycles)
            or boundaries.ndim != 1 or len(boundaries) < 3 or np.any(np.diff(boundaries) <= 0)):
        raise ValueError("invalid G81b idle windows or phase boundaries")
    phase = np.searchsorted(boundaries, starts, side="right") - 1
    in_sleep = (phase >= 0) & (phase < len(boundaries) - 1) & (phase % 2 == 1)
    candidates = np.flatnonzero(in_sleep)
    return candidates[starts[candidates] + window_cycles <= boundaries[phase[candidates] + 1]]


def duty_cycle(window_ps, rng):
    """Draw 2?50 ms phase durations, rounding to full windows, to at least 200 ms."""
    target_ps = PS_PER_S // 5
    durations = []
    total_ps = 0
    while total_ps < target_ps:
        n = round(rng.uniform(0.002, 0.050) * PS_PER_S / window_ps)
        durations.append(n)
        total_ps += n * window_ps
    return np.array(durations, dtype=np.int64)


def toggle_power(toggles, block_mean_W):
    """Scale regional toggle rows to the program's mean dynamic block power."""
    toggles = np.asarray(toggles)
    if (toggles.ndim != 2 or toggles.shape[1] != 16 or not len(toggles)
            or np.any(~np.isfinite(toggles) | (toggles < 0)) or toggles.sum() <= 0):
        raise ValueError("program needs nonnegative finite toggles with nonzero total activity")
    if not np.isfinite(block_mean_W) or block_mean_W <= 0:
        raise ValueError("program needs finite positive mean power")
    return toggles * (block_mean_W / toggles.sum(axis=1).mean())


def program_trace(active_region_W, sleep_region_W, sleep_rows, layout, grid, clock_ps, window_cycles, phase_windows):
    """Build alternating active and sleep phases and integrate the retained slots.

    Every active phase starts at the program's first power row and repeats in
    order. Sleep phases replay the supplied G81b sleep maps in their recorded
    order. Indices are zero-based timeline rows in the program or in idle,
    selected by source_window_sleep. Solver state carries across phases.
    """
    active_region_W = np.asarray(active_region_W, dtype=float)
    sleep_region_W = np.asarray(sleep_region_W, dtype=float)
    sleep_rows = np.asarray(sleep_rows)
    phases = np.asarray(phase_windows)
    if (active_region_W.ndim != 2 or active_region_W.shape[1] != 16 or not len(active_region_W)
            or not np.all(np.isfinite(active_region_W) & (active_region_W >= 0))):
        raise ValueError("need finite nonnegative regional power for the active replay")
    if (sleep_region_W.shape != (len(sleep_rows), 16) or sleep_rows.ndim != 1 or not len(sleep_rows)
            or sleep_rows.dtype.kind not in "iu" or np.any(sleep_rows < 0) or np.any(np.diff(sleep_rows) <= 0)
            or not np.all(np.isfinite(sleep_region_W) & (sleep_region_W >= 0))):
        raise ValueError("need finite sleep maps and their ordered G81b idle timeline indices")
    if phases.ndim != 1 or not len(phases) or phases.dtype.kind not in "iu" or np.any(phases < 1):
        raise ValueError("phase durations must be positive integer window counts")
    clock_ps, window_cycles = map(index, (clock_ps, window_cycles))
    if min(clock_ps, window_cycles) < 1:
        raise ValueError("program needs positive cycle timing")
    slot_ps = round(grid.dt * PS_PER_S)
    if grid.dt != slot_ps / PS_PER_S or slot_ps < 1:
        raise ValueError("slot duration must be a whole number of picoseconds")
    window_ps = clock_ps * window_cycles
    boundaries = np.r_[0, np.cumsum(phases, dtype=np.int64)]
    n_slots, dropped_ps = divmod(int(boundaries[-1]) * window_ps, slot_ps)
    if not n_slots:
        raise ValueError("program does not cover a full filter slot")

    n_windows = int(boundaries[-1])
    source_rows = np.empty(n_windows, dtype=np.int64)
    source_sleep = np.zeros(n_windows, dtype=bool)
    region_W = np.empty((n_windows, 16))
    for i, (start, stop) in enumerate(pairwise(boundaries)):
        where = slice(start, stop)
        if i % 2:
            rows = np.arange(stop - start) % len(sleep_rows)
            source_rows[where] = sleep_rows[rows]
            source_sleep[where] = True
            region_W[where] = sleep_region_W[rows]
        else:
            rows = np.arange(stop - start) % len(active_region_W)
            source_rows[where] = rows
            region_W[where] = active_region_W[rows]

    end_ps = n_slots * slot_ps
    whole, tail_ps = divmod(end_ps, window_ps)
    n_used = whole + bool(tail_ps)
    edges_ps = window_ps * np.arange(n_used + 1, dtype=np.int64)
    edges_ps[-1] = end_ps
    cpu_W = slot_power(edges_ps / PS_PER_S, region_W[:n_used], grid) @ layout.cpu_regions + layout.dark_W
    top_W = np.broadcast_to(layout.top_W, cpu_W.shape).copy()

    # Independent integral of full windows and the part of the final window
    # that overlaps the retained slots, including all retained sleep load.
    energy = region_W[:whole].sum(axis=0) * (window_ps / PS_PER_S)
    if tail_ps:
        energy += region_W[whole] * (tail_ps / PS_PER_S)
    cpu_J = energy @ layout.cpu_regions + layout.dark_W * (end_ps / PS_PER_S)
    top_J = layout.top_W * (end_ps / PS_PER_S)
    for bins, total_J in ((cpu_W, cpu_J), (top_W, top_J)):
        if not np.allclose(bins.sum(axis=0) * grid.dt, total_J, rtol=1e-11, atol=0):
            raise ValueError("slot integration changed the retained source energy")

    slot_start_ps = slot_ps * np.arange(n_slots, dtype=np.int64)
    slot_end_ps = slot_start_ps + slot_ps
    return {
        "top_W": top_W, "bot_W": cpu_W, "rail_W": np.column_stack((top_W.sum(axis=1), cpu_W.sum(axis=1))),
        "slot_start_s": slot_start_ps / PS_PER_S, "slot_end_s": grid.sample_times(n_slots),
        "source_first": slot_start_ps // window_ps,
        "source_stop": (slot_end_ps + window_ps - 1) // window_ps,
        "source_window_start_cycles": window_cycles * np.arange(n_windows, dtype=np.int64),
        "source_window_rows": source_rows, "source_window_sleep": source_sleep,
        "source_window_core_W": region_W.sum(axis=1),
        "source_energy_J": np.array([top_J, cpu_J]),
        "phase_boundaries_cycles": boundaries * window_cycles,
        "dropped_ps": dropped_ps,
    }
