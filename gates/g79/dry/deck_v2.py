"""G79 Amendment 2 stage CLI: re-freeze plants with stimulus units, adopt v1 pilot, and score the full deck.

- `freeze <out> --stim-dir gates/g79/runs/stim-v1`: verifies rebuilt plan.json/loads.npz match v1,
  authenticates the stimulus batch against `excite-probe-v3.json`, refits only the full/reduced
  readouts with stimulus traces added, computes LOO gain stability, and writes a new versioned dir.
- `adopt-pilot <out>`: verifies and copies v1's `ref.npz`/`d4.npz` into `<out>`, writes a v2
  `record.json` matching `deck_solve.solve`'s container key schema, and verifies `pilot_receipt.json`
  through `deck_solve.verify_pilot_receipt` so `run_deck.sh <out> --units d0,d1,d2,d3` can resume.
- `score <out>`: authenticates all six completed units, scores directions 0..4 via `deck_score`,
  computes `step-deck.md` residual diagnostics and v2 vs v1 real-train RMSE, and writes `deck_receipt.json`.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import math
import platform
import shutil
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from scipy import stats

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
DECK_RECEIPT_FILE = "deck_receipt.json"
DEFAULT_STIM_DIR = cost.ROOT / "gates/g79/runs/stim-v1"
DEFAULT_V1_DIR = stim_solve.STEP_DECK_V1_DIR
DIAG_MAX_LAG = 50  # 25 ms on the 0.5 ms slot grid (step-deck.md)
DIAG_ALPHA = 0.01  # nominal 99% simultaneous Bonferroni family


def _load_train_context(*, truth_record_path=None, truth_record_sha=None, truth_dir=None, p0_sha=None, d_sha=None):
    """Load verified train-only P0, D, prior, and (u, y) traces from pinned truth-v2."""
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
    rail_rows = np.kron(np.eye(2), np.ones((1, p_train.shape[1] // 2)))
    prior = floor.incremental_prior(p_train, p0, rail_rows)
    basis_d = prior.D
    if deck_solve.array_sha256(p0) != expected_p0:
        raise ValueError(f"P0 SHA-256 mismatch: got {deck_solve.array_sha256(p0)}, expected {expected_p0}")
    if deck_solve.array_sha256(basis_d) != expected_d:
        raise ValueError(f"D SHA-256 mismatch: got {deck_solve.array_sha256(basis_d)}, expected {expected_d}")

    traces, sensor_ref = deck_score.train_traces(
        train_plan, train_workloads, train_raw, stack.ambient_K, p0, prior, prefix=PREAMBLE_SLOTS
    )
    return rec, pins, stack, sites, dies, train_plan, train_raw, p0, basis_d, prior, traces, sensor_ref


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
        probe_path, probe_sha=probe_sha, stim_slots=stim_slots, dwell_slots=dwell_slots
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
    p_top, p_bot, d_bot = p0[:n_bins], p0[n_bins:], basis_d[n_bins:]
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
        g_p = excite_probe.dc_gain(direct_probe.fit_plant([real_traces[q] for q in progs if q != p] + stim_list, poles, GRID.dt).C, m)
        real_loo[p] = [float(np.linalg.norm(g_p[:, j] - g_full[:, j]) / g_norms[j]) for j in range(m)]

    real_list = [real_traces[p] for p in progs]
    stim_loo = {}
    for s in stim_names:
        g_s = excite_probe.dc_gain(direct_probe.fit_plant(real_list + [stim_traces[k] for k in stim_names if k != s], poles, GRID.dt).C, m)
        stim_loo[s] = [float(np.linalg.norm(g_s[:, j] - g_full[:, j]) / g_norms[j]) for j in range(m)]

    return {
        "dc_gain_norm_K_per_W": g_norms,
        "real_programs": real_loo,
        "real_max_gain_change": np.max(list(real_loo.values()), axis=0).tolist(),
        "stimulus_units_reported": stim_loo,
        "stimulus_max_gain_change": np.max(list(stim_loo.values()), axis=0).tolist() if stim_loo else [],
    }


def _verify_and_stage_v1_plan(out, v1_dir, *, truth_record_path=None, truth_record_sha=None, truth_dir=None, p0_sha=None, d_sha=None, rebuild_plan=True):
    """Require rebuilt plan.json and loads.npz to hash-equal v1's, then copy verified files into `out`."""
    v1_dir = Path(v1_dir)
    v1_plan_doc, v1_plan_sha, _, _, _, _ = deck_solve.load_plan(v1_dir, p0_sha=p0_sha, d_sha=d_sha)
    v1_loads_sha = v1_plan_doc["loads_sha256"]

    if rebuild_plan:
        with TemporaryDirectory(prefix=".replan-check-", dir=out.parent) as tmp:
            rebuilt = Path(tmp) / "rebuilt"
            deck.plan(rebuilt, truth_record_path=truth_record_path, truth_record_sha=truth_record_sha, truth_dir=truth_dir)
            if manifest.file_sha256(rebuilt / deck_solve.LOADS_FILE) != v1_loads_sha:
                raise ValueError("rebuilt loads.npz SHA-256 differs from v1; stopping re-pilot")
            if manifest.file_sha256(rebuilt / deck_solve.PLAN_FILE) != v1_plan_sha:
                raise ValueError("rebuilt plan.json SHA-256 differs from v1; stopping re-pilot")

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
    out, stim_dir, v1_dir = Path(out), Path(stim_dir), Path(v1_dir)
    if out.exists():
        raise FileExistsError(f"output directory already exists (records are never overwritten): {out}")

    expected_p0 = deck_solve.P0_SHA256 if p0_sha is None else p0_sha
    expected_d = deck_solve.D_SHA256 if d_sha is None else d_sha
    rec, pins, stack, sites, dies, train_plan, train_raw, p0, basis_d, prior, traces, sensor_ref = _load_train_context(
        truth_record_path=truth_record_path,
        truth_record_sha=truth_record_sha,
        truth_dir=truth_dir,
        p0_sha=expected_p0,
        d_sha=expected_d,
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

    frozen = deck_score.freeze_plants(
        traces,
        train_raw,
        stack.ambient_K,
        prefix=PREAMBLE_SLOTS,
        extra_readout_traces=[stim_traces[name] for name in stim_solve.UNIT_NAMES],
    )
    full, reduced = frozen["full"], frozen["reduced"]
    poles = tuple(frozen["poles_s"])
    poles_arr = np.ascontiguousarray(poles, dtype="<f8")
    sensor_ref_arr = np.ascontiguousarray(sensor_ref, dtype="<f8")

    # Verify v1 invariants (tau1, poles, A, B, sensor_ref must stay bit-identical to v1).
    # load_freeze raises if v1's freeze is missing, so the readout-only check cannot be skipped.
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
    with TemporaryDirectory(prefix=".freeze-", dir=out) as scratch:
        staged = Path(scratch) / deck_solve.PLANTS_FILE
        np.savez_compressed(staged, **arrays)
        plants_sha = manifest.file_sha256(staged)
        staged.replace(out / deck_solve.PLANTS_FILE)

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
        **{f"{k}_sha256": deck_solve.array_sha256(arrays[k]) for k in ("full_A", "full_B", "full_C", "reduced_A", "reduced_B", "reduced_C", "sensor_ref")},
        "train_programs": sorted(train_plan),
        "stimulus_dir": stim_dir.resolve().relative_to(cost.ROOT).as_posix() if stim_dir.resolve().is_relative_to(cost.ROOT) else stim_dir.as_posix(),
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


def adopt_pilot(out, *, v1_dir=DEFAULT_V1_DIR):
    """Adopt verified v1 pilot units (ref, d4) into a frozen v2 directory so `deck_solve.solve` can resume d0-d3."""
    out, v1_dir = Path(out), Path(v1_dir)
    plan_doc, plan_sha, _, sites, dies, _ = deck_solve.load_plan(out)
    v1_plan_doc, v1_plan_sha, _, _, _, _ = deck_solve.load_plan(v1_dir)
    if plan_sha != v1_plan_sha or plan_doc["loads_sha256"] != v1_plan_doc["loads_sha256"]:
        raise ValueError("v2 plan.json or loads.npz differs from v1; refusing to adopt pilot")

    freeze_doc, freeze_sha, _, _, _ = deck_solve.load_freeze(out)
    v1_record = json.loads((v1_dir / deck_solve.RECORD_FILE).read_bytes())
    v1_key = v1_record.get("key", {})
    if v1_key.get("plan_sha256") != v1_plan_sha or v1_key.get("loads_sha256") != v1_plan_doc["loads_sha256"]:
        raise ValueError("v1 record.json key disagrees with pinned plan.json/loads.npz")

    # Ensure current repo solve-code and stack hashes still match v1's container key before adopting.
    v1_inputs = v1_key.get("inputs_sha256", {})
    stack_rel = cost.STACK.relative_to(cost.ROOT).as_posix()
    expected_repo_inputs = {
        **{p.relative_to(cost.ROOT).as_posix(): h for p, h in deck_solve.solve_code_pins().items()},
        stack_rel: plan_doc["inputs_sha256"][stack_rel],
    }
    for rel, digest in expected_repo_inputs.items():
        if v1_inputs.get(rel) != digest:
            raise ValueError(f"solve input {rel} hash differs from v1 record key; container resume would fail")

    v1_units = v1_record.get("units", {})
    pilot_units = {}
    for name in deck_solve.PILOT_UNITS:
        if name not in v1_units or v1_units[name].get("state") != "done":
            raise ValueError(f"v1 pilot unit {name!r} is not completed")
        deck_solve.verify_unit_output(v1_dir, name, plan_doc["units"][name], v1_units[name], sites, dies)
        src = v1_dir / v1_units[name]["site_file"]
        dst = out / v1_units[name]["site_file"]
        expected_sha = v1_units[name]["site_sha256"]
        if dst.exists():
            if manifest.file_sha256(dst) != expected_sha:
                raise FileExistsError(f"existing {dst} hash disagrees with v1 pilot unit {name}")
        else:
            with TemporaryDirectory(prefix=f".adopt-{name}-", dir=out) as scratch:
                staged = Path(scratch) / dst.name
                shutil.copyfile(src, staged)
                if manifest.file_sha256(staged) != expected_sha:
                    raise ValueError(f"copied {name} SHA-256 disagrees with v1")
                staged.replace(dst)
        pilot_units[name] = v1_units[name]

    # Inherit v1's container key (including /opt/3d-ice/* pins and Linux runtime) and swap only the v2 freeze pins.
    v2_record = {
        "key": {**v1_key, "freeze_sha256": freeze_sha, "plants_sha256": freeze_doc["plants_sha256"]},
        "units": pilot_units,
        "complete": False,
        "wall_s": v1_record["wall_s"],
        "peak_ram_bytes": v1_record["peak_ram_bytes"],
        "peak_ram_source": v1_record["peak_ram_source"],
    }
    record_path = out / deck_solve.RECORD_FILE
    if record_path.exists():
        if json.loads(record_path.read_bytes()) != v2_record:
            raise FileExistsError(f"{record_path} already exists with different state; refusing to overwrite")
    else:
        deck_solve.write_json_atomic(v2_record, record_path)

    if not (out / deck_solve.PILOT_RECEIPT_FILE).is_file():
        deck_solve.write_pilot_receipt(out)
    receipt = deck_solve.verify_pilot_receipt(out, plan_doc, plan_sha, freeze_doc, freeze_sha, pilot_units, sites, dies)
    return v2_record, receipt


def _pearson_centered(x, y):
    if x.size < 2 or float(np.min(x)) == float(np.max(x)) or float(np.min(y)) == float(np.max(y)):
        return None
    xc = x - x.mean()
    yc = y - y.mean()
    nx = float(np.linalg.norm(xc))
    ny = float(np.linalg.norm(yc))
    if nx == 0.0 or ny == 0.0 or not (math.isfinite(nx) and math.isfinite(ny)):
        return None
    r = float(np.dot(xc, yc) / (nx * ny))
    return r if math.isfinite(r) else None


def residual_diagnostics(R, q, full_plant, *, max_lag=DIAG_MAX_LAG, alpha=DIAG_ALPHA):
    """L87 deck residual autocorrelation (lags 1..max_lag) and driven-input correlation (lags 0..max_lag)."""
    R = np.asarray(R, dtype=np.float64)
    q = np.asarray(q, dtype=np.float64)
    n_slots, n_sites, n_dirs = R.shape
    predicted = full_plant.markov(n_slots).cumsum(axis=0)[:, :, :n_dirs] * q
    resid = R - predicted  # observed minus predicted (step-deck.md)

    ac_entries, ic_entries = [], []
    ac_unavail = ic_unavail = zero_lag_unavail = 0
    for j in range(n_dirs):
        for s in range(n_sites):
            e = resid[:, s, j]
            for lag in range(1, max_lag + 1):
                r = _pearson_centered(e[lag:], e[:-lag])
                if r is None:
                    ac_unavail += 1
                else:
                    ac_entries.append((j, s, lag, n_slots - lag, r))
            for lag in range(max_lag + 1):
                # Preamble increments are 0; hold increments are q[j]. lag=0 is constant and marked unavailable.
                u_lag = np.empty(n_slots, dtype=np.float64)
                u_lag[:lag] = 0.0
                u_lag[lag:] = q[j]
                r = _pearson_centered(e, u_lag)
                if r is None:
                    ic_unavail += 1
                    if lag == 0:
                        zero_lag_unavail += 1
                else:
                    ic_entries.append((j, s, lag, n_slots, r))

    m_total = len(ac_entries) + len(ic_entries)
    alpha_half = alpha / (2 * m_total) if m_total > 0 else None
    z_crit = float(stats.norm.isf(alpha_half)) if alpha_half is not None else None
    t_crit = float(stats.t.isf(alpha_half, df=n_slots - 2)) if alpha_half is not None else None
    ic_band = float(t_crit / math.sqrt(t_crit**2 + n_slots - 2)) if t_crit is not None else None

    def _summarize(entries, band_for_n):
        by_dir = {}
        overall_max = None
        total_exc = 0
        bands = []
        for j in range(n_dirs):
            sub = [row for row in entries if row[0] == j]
            exc = 0
            best = None
            rs = []
            for _, s, lag, n, r in sub:
                b = band_for_n(n)
                bands.append(b)
                rs.append(r)
                exceeded = abs(r) > b
                if exceeded:
                    exc += 1
                if best is None or abs(r) > abs(best["r"]):
                    best = {"r": r, "direction": j, "site": s, "lag": lag, "n": n, "band": b, "exceeded": exceeded}
            total_exc += exc
            if best is not None and (overall_max is None or abs(best["r"]) > abs(overall_max["r"])):
                overall_max = best
            by_dir[str(j)] = {
                "computable": len(sub),
                "exceedances": exc,
                "min_r": min(rs) if rs else None,
                "max_r": max(rs) if rs else None,
                "max_abs": best,
            }
        return {
            "computable": len(entries),
            "exceedances": total_exc,
            "band_range": [min(bands), max(bands)] if bands else None,
            "max_abs": overall_max,
            "by_direction": by_dir,
        }

    ac_summary = _summarize(ac_entries, lambda n: float(z_crit / math.sqrt(n)))
    ic_summary = _summarize(ic_entries, lambda _n: ic_band)
    return {
        "max_lag": max_lag,
        "family_alpha": alpha,
        "computable_M": m_total,
        "bonferroni_two_sided_alpha": (alpha / m_total) if m_total > 0 else None,
        "unavailable": {
            "total": ac_unavail + ic_unavail,
            "autocorr": ac_unavail,
            "input_corr": ic_unavail,
            "zero_lag_input": zero_lag_unavail,
        },
        "autocorr": {**ac_summary, "unavailable": ac_unavail},
        "input_corr": {**ic_summary, "unavailable": ic_unavail, "band": ic_band},
        "total_exceedances": ac_summary["exceedances"] + ic_summary["exceedances"],
        "vetoes_adequacy": False,
    }


def _full_cost_summary(record, units_rec):
    unit_costs = {}
    wall_ok = scratch_ok = True
    ram_values = []
    container_peak = record.get("peak_ram_bytes")
    if isinstance(container_peak, (int, float)) and not isinstance(container_peak, bool) and np.isfinite(container_peak):
        ram_values.append(int(container_peak))

    total_wall = 0.0
    for name in deck_solve.UNIT_NAMES:
        u = units_rec[name]
        wall_s = u.get("elapsed_s")
        scratch = u.get("scratch_peak_bytes")
        attempts = u.get("attempts") or []
        attempt_ram = attempts[-1].get("peak_ram_bytes") if attempts else None
        if isinstance(attempt_ram, (int, float)) and not isinstance(attempt_ram, bool) and np.isfinite(attempt_ram):
            ram_values.append(int(attempt_ram))
        valid_wall = isinstance(wall_s, (int, float)) and not isinstance(wall_s, bool) and np.isfinite(wall_s) and wall_s >= 0
        valid_scratch = isinstance(scratch, (int, float)) and not isinstance(scratch, bool) and np.isfinite(scratch) and scratch >= 0
        if valid_wall:
            total_wall += float(wall_s)
        u_wall_ok = bool(valid_wall and float(wall_s) <= deck_solve.MAX_UNIT_WALL_S)
        u_scratch_ok = bool(valid_scratch and int(scratch) <= deck_solve.MAX_UNIT_SCRATCH_BYTES)
        wall_ok = wall_ok and u_wall_ok
        scratch_ok = scratch_ok and u_scratch_ok
        unit_costs[name] = {
            "wall_s": float(wall_s) if valid_wall else None,
            "conversion_s": float(u["conversion_s"]) if "conversion_s" in u else None,
            "solve_s": float(u["solve_s"]) if "solve_s" in u else None,
            "parse_s": float(u["parse_s"]) if "parse_s" in u else None,
            "scratch_peak_bytes": int(scratch) if valid_scratch else None,
            "retained_site_bytes": int(u["retained_site_bytes"]) if "retained_site_bytes" in u else None,
            "peak_ram_bytes": int(attempt_ram) if isinstance(attempt_ram, (int, float)) and not isinstance(attempt_ram, bool) else None,
            "wall_ok": u_wall_ok,
            "scratch_ok": u_scratch_ok,
        }

    peak_ram = max(ram_values) if ram_values else None
    ram_ok = bool(peak_ram is not None and 0 <= peak_ram <= deck_solve.MAX_CONTAINER_PEAK_RAM_BYTES)
    cost_ok = bool(wall_ok and scratch_ok and ram_ok)
    return cost_ok, {
        "units": unit_costs,
        "sum_unit_wall_s": total_wall,
        "record_wall_s": float(record["wall_s"]) if "wall_s" in record else None,
        "peak_ram_bytes": peak_ram,
        "ram_ok": ram_ok,
        "limits": {
            "max_unit_wall_s": float(deck_solve.MAX_UNIT_WALL_S),
            "max_container_peak_ram_bytes": int(deck_solve.MAX_CONTAINER_PEAK_RAM_BYTES),
            "max_unit_scratch_bytes": int(deck_solve.MAX_UNIT_SCRATCH_BYTES),
        },
        "pass": cost_ok,
    }


def score(
    out,
    *,
    v1_dir=DEFAULT_V1_DIR,
    truth_record_path=None,
    truth_record_sha=None,
    truth_dir=None,
    preamble_record_path=None,
    preamble_record_sha=None,
    steady_path=None,
):
    """Score a completed 6-unit step-deck directory (directions 0..4) and write `deck_receipt.json`."""
    start = perf_counter()
    out, v1_dir = Path(out), Path(v1_dir)
    plan_doc, plan_sha, _, sites, dies, _ = deck_solve.load_plan(out)
    freeze_doc, freeze_sha, full_plant, reduced_plant, _ = deck_solve.load_freeze(out)

    record_bytes = (out / deck_solve.RECORD_FILE).read_bytes()
    record_sha = sha256(record_bytes).hexdigest()
    record = json.loads(record_bytes)
    rec_key = record.get("key", {})
    units_rec = record.get("units", {})
    if (
        record.get("complete") is not True
        or rec_key.get("plan_sha256") != plan_sha
        or rec_key.get("loads_sha256") != plan_doc["loads_sha256"]
        or rec_key.get("freeze_sha256") != freeze_sha
        or rec_key.get("plants_sha256") != freeze_doc["plants_sha256"]
        or set(units_rec) != set(deck_solve.UNIT_NAMES)
        or any(units_rec[n].get("state") != "done" for n in deck_solve.UNIT_NAMES)
    ):
        raise ValueError("record.json is incomplete or disagrees with current plan/freeze/units")

    temps = {
        name: deck_solve.verify_unit_output(out, name, plan_doc["units"][name], units_rec[name], sites, dies)
        for name in deck_solve.UNIT_NAMES
    }
    preamble_rows = plan_doc["preamble_slots"] * GRID.m
    ref_temps = temps["ref"]
    preamble_exact_by_unit = {
        f"d{j}": bool(np.array_equal(temps[f"d{j}"][:preamble_rows], ref_temps[:preamble_rows])) for j in range(5)
    }
    preamble_exact = all(preamble_exact_by_unit.values())

    dirs = (0, 1, 2, 3, 4)
    q = [plan_doc["units"][f"d{j}"]["q_W"] for j in dirs]
    response_r = np.stack([deck_score.response(temps[f"d{j}"], ref_temps, plan_doc["ambient_K"]) for j in dirs], axis=2)
    scored = deck_score.score(response_r, q, dirs, full_plant, reduced_plant)

    steady, handoff, preamble_sha, steady_sha = deck_solve._load_preamble_baseline(
        plan_doc,
        sites,
        preamble_record_path=preamble_record_path,
        preamble_record_sha=preamble_record_sha,
        steady_path=steady_path,
    )
    absolute = deck_score.absolute_check(ref_temps, steady, handoff)
    diag = residual_diagnostics(response_r, q, full_plant)
    cost_ok, cost_summary = _full_cost_summary(record, units_rec)

    # Full-workload train RMSE on the 12 real train programs (step-deck.md <= 0.1 K limit), v2 vs v1.
    _, _, _, _, _, _, _, _, _, _, traces, _ = _load_train_context(
        truth_record_path=truth_record_path, truth_record_sha=truth_record_sha, truth_dir=truth_dir
    )
    train_progs = sorted(traces)
    trace_list = [traces[p] for p in train_progs]
    _, v1_freeze_sha, v1_full_plant, _, _ = deck_solve.load_freeze(v1_dir)
    v2_train_rmse = direct_probe.prediction_rmse(full_plant, trace_list)
    v1_train_rmse = direct_probe.prediction_rmse(v1_full_plant, trace_list)
    train_rmse_pass = bool(math.isfinite(v2_train_rmse) and v2_train_rmse <= deck_score.LIMIT_K)
    train_rmse = {
        "v2_K": v2_train_rmse,
        "v1_K": v1_train_rmse,
        "limit_K": deck_score.LIMIT_K,
        "pass": train_rmse_pass,
        "v1_freeze_sha256": v1_freeze_sha,
        "train_programs": train_progs,
        "v2_by_program_K": {p: direct_probe.prediction_rmse(full_plant, [traces[p]]) for p in train_progs},
        "v1_by_program_K": {p: direct_probe.prediction_rmse(v1_full_plant, [traces[p]]) for p in train_progs},
    }

    measured_valid = bool(scored["measured_valid"])
    deck_pass = bool(scored["deck_pass"])
    control_fails = bool(scored["control_fails"])
    absolute_pass = bool(absolute["pass"])
    receipt = {
        "plan_sha256": plan_sha,
        "freeze_sha256": freeze_sha,
        "plants_sha256": freeze_doc["plants_sha256"],
        "record_sha256": record_sha,
        "unit_site_sha256": {name: units_rec[name]["site_sha256"] for name in deck_solve.UNIT_NAMES},
        "preamble_record_sha256": preamble_sha,
        "steady_sha256": steady_sha,
        "preamble_rows": preamble_rows,
        "preamble_exact": preamble_exact,
        "preamble_exact_by_unit": preamble_exact_by_unit,
        "measured_valid": measured_valid,
        "deck_pass": deck_pass,
        "control_fails": control_fails,
        "absolute_pass": absolute_pass,
        "train_rmse_pass": train_rmse_pass,
        "cost_ok": cost_ok,
        "pass": bool(preamble_exact and measured_valid and deck_pass and control_fails and absolute_pass and train_rmse_pass),
        "train_rmse": deck_solve._json_safe(train_rmse),
        "scored": deck_solve._json_safe(scored),
        "absolute": deck_solve._json_safe(absolute),
        "residual_diagnostics": deck_solve._json_safe(diag),
        "cost_summary": deck_solve._json_safe(cost_summary),
        "wall_s": perf_counter() - start,
    }
    deck_solve.write_json_atomic(receipt, out / DECK_RECEIPT_FILE)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)

    p_freeze = sub.add_parser("freeze", help="re-freeze full/reduced plants with stimulus units into a new dir")
    p_freeze.add_argument("out", type=Path, help="new step-deck-v2 directory (refused if it exists)")
    p_freeze.add_argument("--stim-dir", type=Path, default=DEFAULT_STIM_DIR)
    p_freeze.add_argument("--v1-dir", type=Path, default=DEFAULT_V1_DIR)

    p_adopt = sub.add_parser("adopt-pilot", help="adopt verified v1 ref/d4 into a frozen v2 dir for d0-d3 resume")
    p_adopt.add_argument("out", type=Path, help="frozen step-deck-v2 directory")
    p_adopt.add_argument("--v1-dir", type=Path, default=DEFAULT_V1_DIR)

    p_score = sub.add_parser("score", help="score all 5 directions of a completed step-deck dir and write deck_receipt.json")
    p_score.add_argument("out", type=Path, help="completed step-deck-v2 directory")
    p_score.add_argument("--v1-dir", type=Path, default=DEFAULT_V1_DIR)

    args = parser.parse_args(argv)
    if args.stage == "freeze":
        doc = freeze(args.out, stim_dir=args.stim_dir, v1_dir=args.v1_dir)
        out_summary = {
            "out": str(args.out),
            "plan_sha256": doc["plan_sha256"],
            "plants_sha256": doc["plants_sha256"],
            "real_max_gain_change": doc["loo"]["real_max_gain_change"],
            "wall_s": round(doc["wall_s"], 3),
        }
    elif args.stage == "adopt-pilot":
        record, receipt = adopt_pilot(args.out, v1_dir=args.v1_dir)
        out_summary = {
            "out": str(args.out),
            "adopted_units": sorted(record["units"]),
            "complete": record["complete"],
            "pilot_pass": receipt["pass"],
            "freeze_sha256": record["key"]["freeze_sha256"],
        }
    else:
        receipt = score(args.out, v1_dir=args.v1_dir)
        out_summary = {
            "out": str(args.out),
            "pass": receipt["pass"],
            "deck_pass": receipt["deck_pass"],
            "control_fails": receipt["control_fails"],
            "absolute_pass": receipt["absolute_pass"],
            "train_rmse_v2_K": receipt["train_rmse"]["v2_K"],
            "train_rmse_v1_K": receipt["train_rmse"]["v1_K"],
            "settled_gain_pooled": receipt["scored"]["model"]["settled_gain"]["pooled"],
            "residual_exceedances": receipt["residual_diagnostics"]["total_exceedances"],
            "wall_s": round(receipt["wall_s"], 3),
        }
    print(json.dumps(out_summary, indent=2))


if __name__ == "__main__":
    main()
