"""G79 independent step-deck solve stage and validation contract (separately pinned)."""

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

from gates.g79.dry import cost, deck_score, truth
from opentsense import manifest
from opentsense.estimate.dynamic import Plant
from opentsense.stack import model

GRID = truth.GRID
PREAMBLE_SLOTS = 620
STEP_SLOTS = 520
TOTAL_SLOTS = PREAMBLE_SLOTS + STEP_SLOTS
STEP_Q = (-0.030, 0.080, -0.090, -0.065, 0.065)
UNIT_NAMES = ("ref", "d0", "d1", "d2", "d3", "d4")
PILOT_UNITS = ("ref", "d4")
P0_SHA256 = "8c825afbe08cbe10a0d3b05686b8a300dc4df5aaf450ead1be1ca0a6b4a13e8b"
D_SHA256 = "e32301c717e321e859ac969ec579d7b22ddd1f5c4d0a4cfd9333f8b016668d59"
TRUTH_V2_RECORD = Path(__file__).resolve().parent / "record/truth-v2.json"
TRUTH_V2_DIR = cost.ROOT / "gates/g79/runs/truth-v2"
TRUTH_V2_SHA = "b974d7e68153f27b566be6ce40a6ccbd64073c95e587369a67870821f2085ca1"
PREAMBLE_STEADY_PATH = cost.ROOT / "gates/g79/runs/preamble-v1/steady.npy"
PLAN_FILE = "plan.json"
LOADS_FILE = "loads.npz"
FREEZE_FILE = "freeze.json"
PLANTS_FILE = "plants.npz"
RECORD_FILE = "record.json"
PILOT_RECEIPT_FILE = "pilot_receipt.json"
MAX_UNIT_WALL_S = float(cost.TIMEOUT_S)
MAX_CONTAINER_PEAK_RAM_BYTES = 6 * 1024**3  # matches run_deck.sh --memory 6g
MAX_UNIT_SCRATCH_BYTES = 2 * 1024**3  # headroom above ~0.86 GB per-unit scratch estimate
SOLVE_CODE = (
    "gates/g79/dry/cost.py",
    "gates/g79/dry/truth.py",
    "opentsense/estimate/trace.py",
    "opentsense/stack/to_3dice.py",
    "opentsense/stack/model.py",
    "opentsense/thermal/run.py",
)


def array_sha256(arr):
    """SHA-256 of row-major little-endian float64 bytes."""
    return sha256(np.ascontiguousarray(arr, dtype="<f8").tobytes()).hexdigest()


def write_json_atomic(obj, path):
    """L9/L31/L42: write strict UTF-8 JSON to a sibling temp file and atomically replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{target.name}-", dir=target.parent) as scratch:
        staged = Path(scratch) / target.name
        staged.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        staged.replace(target)


def parse_units(spec):
    if spec is None:
        return UNIT_NAMES
    names = tuple(s.strip() for s in spec.split(",") if s.strip()) if isinstance(spec, str) else tuple(spec)
    if not names or len(set(names)) != len(names) or any(n not in UNIT_NAMES for n in names):
        raise ValueError(f"units must be a nonempty subset of {UNIT_NAMES}, got {spec!r}")
    return names


def derive_unit_loads(p0, basis_d, *, q=STEP_Q, preamble_slots=PREAMBLE_SLOTS, step_slots=STEP_SLOTS):
    """Derive the six unit power arrays and constant step maps from P0, D, signed q and slot counts."""
    p0 = np.asarray(p0, dtype=np.float64)
    basis_d = np.asarray(basis_d, dtype=np.float64)
    q_arr = np.asarray(q, dtype=np.float64)
    if (
        p0.ndim != 1
        or len(p0) == 0
        or len(p0) % 2 != 0
        or basis_d.shape != (len(p0), len(q_arr))
        or len(q_arr) != len(UNIT_NAMES) - 1
        or not (np.isfinite(p0).all() and np.isfinite(basis_d).all() and np.isfinite(q_arr).all())
        or np.any(q_arr == 0)
        or preamble_slots < 1
        or step_slots < 1
    ):
        raise ValueError("invalid P0, D, q or slot counts for step deck")

    n_bins = len(p0) // 2
    total_slots = preamble_slots + step_slots
    top_ref = p0[:n_bins]
    bot_ref = p0[n_bins:]
    unit_powers, step_maps = {}, {}

    for idx, name in enumerate(UNIT_NAMES):
        direction = None if idx == 0 else idx - 1
        q_val = 0.0 if direction is None else float(q_arr[direction])
        step_map = p0.copy() if direction is None else p0 + q_val * basis_d[:, direction]
        if not np.isfinite(step_map).all() or np.any(step_map < 0):
            raise ValueError(f"{name}: negative or nonfinite bin power (min={float(step_map.min()):.6g} W)")
        if not np.allclose(step_map[:n_bins], top_ref, rtol=0, atol=1e-12):
            raise ValueError(f"{name}: top-die power map differs from P0")
        top_arr = np.repeat(top_ref[None, :], total_slots, axis=0)
        bot_arr = np.concatenate(
            [
                np.repeat(bot_ref[None, :], preamble_slots, axis=0),
                np.repeat(step_map[n_bins:][None, :], step_slots, axis=0),
            ],
            axis=0,
        )
        unit_powers[name] = {"top": top_arr, "bot": bot_arr}
        step_maps[name] = step_map
    return unit_powers, step_maps


def load_plan(out, *, p0_sha=None, d_sha=None, preamble_slots=None, step_slots=None):
    """Read, authenticate, and re-derive every unit load from pinned P0, D, q and slot counts."""
    expected_p0 = P0_SHA256 if p0_sha is None else p0_sha
    expected_d = D_SHA256 if d_sha is None else d_sha
    exp_preamble = PREAMBLE_SLOTS if preamble_slots is None else preamble_slots
    exp_step = STEP_SLOTS if step_slots is None else step_slots
    exp_total = exp_preamble + exp_step
    out = Path(out)
    plan_path = out / PLAN_FILE
    plan_bytes = plan_path.read_bytes()
    plan_sha = sha256(plan_bytes).hexdigest()
    doc = json.loads(plan_bytes)
    if (
        doc.get("loads_file") != LOADS_FILE
        or tuple(doc.get("dies", ())) != ("top", "bot")
        or set(doc.get("units", {})) != set(UNIT_NAMES)
        or doc.get("slot_s") != GRID.dt
        or doc.get("step_s") != GRID.step
        or doc.get("preamble_slots") != exp_preamble
        or doc.get("step_slots") != exp_step
        or doc.get("total_slots") != exp_total
        or doc.get("planned_rows") != exp_total * GRID.m
        or doc.get("step_q_W") != list(STEP_Q)
    ):
        raise ValueError("step-deck plan metadata is invalid or differs from fixed deck parameters")
    loads_path = out / LOADS_FILE
    loads_bytes = truth.read_pinned(loads_path, doc["loads_sha256"])
    with np.load(BytesIO(loads_bytes), allow_pickle=False) as data:
        p0 = data["P0"]
        basis_d = data["D"]
        q_saved = data["q"]
        sites = data["sites"]
        dies = tuple(data["dies"])
        if array_sha256(p0) != expected_p0 or doc["p0_sha256"] != expected_p0:
            raise ValueError("step-deck P0 differs from pinned SHA-256")
        if array_sha256(basis_d) != expected_d or doc["d_sha256"] != expected_d:
            raise ValueError("step-deck D differs from pinned SHA-256")
        if not np.array_equal(q_saved, np.asarray(STEP_Q, dtype=np.float64)):
            raise ValueError("step-deck q differs from declared signed amplitudes")
        if dies != ("top", "bot") or sites.tolist() != doc["sites"]:
            raise ValueError("step-deck dies or sites disagree with plan.json")

        expected_powers, expected_maps = derive_unit_loads(
            p0, basis_d, q=STEP_Q, preamble_slots=exp_preamble, step_slots=exp_step
        )
        unit_powers = {}
        for idx, name in enumerate(UNIT_NAMES):
            meta = doc["units"][name]
            expected_q = 0.0 if idx == 0 else float(STEP_Q[idx - 1])
            expected_dir = None if idx == 0 else idx - 1
            top_w = data[f"{name}_top_W"]
            bot_w = data[f"{name}_bot_W"]
            exp_top = expected_powers[name]["top"]
            exp_bot = expected_powers[name]["bot"]
            exp_map = expected_maps[name]
            if (
                meta.get("direction") != expected_dir
                or meta.get("q_W") != expected_q
                or meta.get("preamble_slots") != exp_preamble
                or meta.get("step_slots") != exp_step
                or meta.get("total_slots") != exp_total
                or meta.get("planned_rows") != exp_total * GRID.m
                or not np.array_equal(top_w, exp_top)
                or not np.array_equal(bot_w, exp_bot)
                or array_sha256(exp_map) != meta.get("step_map_sha256")
                or array_sha256(top_w) != meta.get("load_top_sha256")
                or array_sha256(bot_w) != meta.get("load_bot_sha256")
            ):
                raise ValueError(f"{name}: load array or metadata disagrees with re-derived step deck")
            unit_powers[name] = {"top": top_w, "bot": bot_w}
    bins = tuple(doc["bins_yx"])
    return doc, plan_sha, unit_powers, sites, dies, bins


def verify_unit_output(out, name, planned, unit, sites, dies):
    """Verify a completed step-deck unit archive against its plan and record hashes."""
    file_name = f"{name}.npz"
    n_rows = planned["planned_rows"]
    preamble_rows = planned["preamble_slots"] * GRID.m
    if (
        unit.get("state") != "done"
        or unit.get("site_file") != file_name
        or unit.get("step_map_sha256") != planned["step_map_sha256"]
        or unit.get("load_top_sha256") != planned["load_top_sha256"]
        or unit.get("load_bot_sha256") != planned["load_bot_sha256"]
        or unit.get("step_s") != GRID.step
        or unit.get("site_reduction_exact") is not True
        or unit.get("planned_rows") != n_rows
        or unit.get("preamble_rows") != preamble_rows
        or unit.get("q_W") != planned["q_W"]
        or unit.get("observed_rows_by_die") != dict.fromkeys(dies, n_rows)
    ):
        raise ValueError(f"{name}: missing or invalid completed step-deck unit")
    data_bytes = truth.read_pinned(Path(out) / file_name, unit["site_sha256"])
    with np.load(BytesIO(data_bytes), allow_pickle=False) as data:
        temps = data["temperature_K"]
        expected_samples = preamble_rows + GRID.sample_rows(planned["step_slots"])
        if (
            temps.shape != (n_rows, len(sites))
            or not np.isfinite(temps).all()
            or not np.array_equal(data["sites"], sites)
            or not np.array_equal(data["dies"], dies)
            or not np.array_equal(data["time_s"], GRID.row_times(planned["total_slots"]))
            or not np.array_equal(data["slot_sample_rows"], expected_samples)
            or data["preamble_rows"].item() != preamble_rows
            or float(data["q_W"].item()) != planned["q_W"]
        ):
            raise ValueError(f"{name}: site archive rows, timing or metadata differs from the plan")
    return temps


def load_freeze(out, *, p0_sha=None, d_sha=None):
    """Read and authenticate freeze.json + plants.npz and reconstruct the frozen full and reduced plants."""
    expected_p0 = P0_SHA256 if p0_sha is None else p0_sha
    expected_d = D_SHA256 if d_sha is None else d_sha
    out = Path(out)
    freeze_path = out / FREEZE_FILE
    if not freeze_path.is_file():
        raise ValueError(f"frozen plants required before solving: missing {freeze_path}; run `deck.py freeze {out}` first")
    freeze_bytes = freeze_path.read_bytes()
    freeze_sha = sha256(freeze_bytes).hexdigest()
    doc = json.loads(freeze_bytes)
    poles_doc = doc.get("poles_s")
    tau1 = doc.get("tau1_s")
    if (
        not isinstance(doc, dict)
        or doc.get("plants_file") != PLANTS_FILE
        or doc.get("p0_sha256") != expected_p0
        or doc.get("d_sha256") != expected_d
        or not isinstance(tau1, (int, float))
        or isinstance(tau1, bool)
        or not np.isfinite(tau1)
        or not isinstance(poles_doc, list)
        or len(poles_doc) != 4
    ):
        raise ValueError("freeze.json metadata is invalid or differs from pinned P0/D")
    plants_bytes = truth.read_pinned(out / PLANTS_FILE, doc["plants_sha256"])
    with np.load(BytesIO(plants_bytes), allow_pickle=False) as data:
        arrays = {}
        for key_name in ("full_A", "full_B", "full_C", "reduced_A", "reduced_B", "reduced_C", "sensor_ref"):
            arr = np.asarray(data[key_name], dtype=np.float64)
            if arr.size == 0 or not np.isfinite(arr).all() or array_sha256(arr) != doc.get(f"{key_name}_sha256"):
                raise ValueError(f"plants.npz array {key_name!r} is nonfinite or disagrees with freeze.json")
            arrays[key_name] = arr
        poles_arr = np.asarray(data["poles_s"], dtype=np.float64)
        if poles_arr.shape != (4,) or not np.isfinite(poles_arr).all() or poles_arr.tolist() != poles_doc:
            raise ValueError("plants.npz poles_s disagrees with freeze.json")
    full = Plant(A=arrays["full_A"], B=arrays["full_B"], C=arrays["full_C"])
    reduced = Plant(A=arrays["reduced_A"], B=arrays["reduced_B"], C=arrays["reduced_C"])
    return doc, freeze_sha, full, reduced, arrays["sensor_ref"]


def _json_safe(value):
    """Replace nonfinite floats with None for strict allow_nan=False JSON diagnostic summaries."""
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        fval = float(value)
        return fval if np.isfinite(fval) else None
    return value


def _load_preamble_baseline(plan_doc, sites, *, preamble_record_path=None, preamble_record_sha=None, steady_path=None):
    """Load and authenticate steady and handoff site temperature vectors from pinned preamble-v1."""
    rec_path = truth.PREAMBLE_RECORD if preamble_record_path is None else Path(preamble_record_path)
    rec_sha = truth.PREAMBLE_SHA if preamble_record_sha is None else preamble_record_sha
    st_path = PREAMBLE_STEADY_PATH if steady_path is None else Path(steady_path)

    preamble_rec = json.loads(truth.read_pinned(rec_path, rec_sha))
    key = preamble_rec.get("key", {})
    comp = preamble_rec.get("comparison", {})
    if (
        preamble_rec.get("complete") is not True
        or comp.get("pass") is not True
        or key.get("stack") != plan_doc["stack"]
        or key.get("ambient_K") != plan_doc["ambient_K"]
        or key.get("sites") != plan_doc["sites"]
        or key.get("preamble_slots", {}).get("310ms") != plan_doc["preamble_slots"]
    ):
        raise ValueError("pinned preamble-v1 record disagrees with step-deck plan")

    mean_by_die = key.get("train_mean_W_per_bin", {})
    p0_preamble = np.concatenate([np.asarray(mean_by_die[d], dtype=np.float64) for d in plan_doc["dies"]])
    if array_sha256(p0_preamble) != plan_doc["p0_sha256"]:
        raise ValueError("pinned preamble-v1 P0 disagrees with step-deck plan")

    steady_runs = preamble_rec.get("runs", {}).get("steady", [])
    if not steady_runs or steady_runs[0].get("state") != "done":
        raise ValueError("pinned preamble-v1 record has no completed steady run")
    steady_sha = steady_runs[0]["sites_sha256"]
    steady_bytes = truth.read_pinned(st_path, steady_sha)
    steady_arr = np.load(BytesIO(steady_bytes), allow_pickle=False)
    if steady_arr.shape != (1, len(sites)) or not np.isfinite(steady_arr).all():
        raise ValueError(f"steady.npy shape {steady_arr.shape} differs from (1, {len(sites)}) or is nonfinite")
    steady = np.asarray(steady_arr[0], dtype=np.float64)

    deltas = comp.get("handoff_minus_steady_K")
    if not isinstance(deltas, list) or not deltas:
        raise ValueError("preamble-v1 record missing handoff_minus_steady_K")
    delta = np.asarray(deltas[0], dtype=np.float64)
    if delta.shape != steady.shape or not np.isfinite(delta).all():
        raise ValueError("preamble-v1 handoff_minus_steady_K shape differs from sites or is nonfinite")
    handoff = steady + delta
    return steady, handoff, rec_sha, steady_sha


def _pilot_cost_summary(record, units_rec, *, max_unit_wall_s, max_peak_ram_bytes, max_unit_scratch_bytes):
    """Evaluate pilot wall time, container peak RAM, and per-unit scratch peak against declared budgets."""
    unit_costs = {}
    wall_ok = True
    scratch_ok = True
    ram_values = []
    container_peak = record.get("peak_ram_bytes")
    if isinstance(container_peak, (int, float)) and not isinstance(container_peak, bool) and np.isfinite(container_peak):
        ram_values.append(int(container_peak))
    else:
        ram_values = []

    for name in PILOT_UNITS:
        unit = units_rec[name]
        wall_s = unit.get("elapsed_s")
        scratch_bytes = unit.get("scratch_peak_bytes")
        attempts = unit.get("attempts") or []
        attempt_ram = attempts[-1].get("peak_ram_bytes") if attempts else None
        if isinstance(attempt_ram, (int, float)) and not isinstance(attempt_ram, bool) and np.isfinite(attempt_ram):
            ram_values.append(int(attempt_ram))
        valid_wall = isinstance(wall_s, (int, float)) and not isinstance(wall_s, bool) and np.isfinite(wall_s) and wall_s >= 0
        valid_scratch = (
            isinstance(scratch_bytes, (int, float))
            and not isinstance(scratch_bytes, bool)
            and np.isfinite(scratch_bytes)
            and scratch_bytes >= 0
        )
        unit_wall_ok = bool(valid_wall and float(wall_s) <= max_unit_wall_s)
        unit_scratch_ok = bool(valid_scratch and int(scratch_bytes) <= max_unit_scratch_bytes)
        wall_ok = wall_ok and unit_wall_ok
        scratch_ok = scratch_ok and unit_scratch_ok
        unit_costs[name] = {
            "wall_s": float(wall_s) if valid_wall else None,
            "wall_ok": unit_wall_ok,
            "scratch_peak_bytes": int(scratch_bytes) if valid_scratch else None,
            "scratch_ok": unit_scratch_ok,
        }

    peak_ram_bytes = max(ram_values) if ram_values else None
    ram_ok = bool(peak_ram_bytes is not None and 0 <= peak_ram_bytes <= max_peak_ram_bytes)
    cost_ok = bool(wall_ok and scratch_ok and ram_ok)
    summary = {
        "units": unit_costs,
        "peak_ram_bytes": peak_ram_bytes,
        "ram_ok": ram_ok,
        "limits": {
            "max_unit_wall_s": float(max_unit_wall_s),
            "max_container_peak_ram_bytes": int(max_peak_ram_bytes),
            "max_unit_scratch_bytes": int(max_unit_scratch_bytes),
        },
        "pass": cost_ok,
    }
    return cost_ok, summary


def write_pilot_receipt(
    out,
    *,
    p0_sha=None,
    d_sha=None,
    preamble_slots=None,
    step_slots=None,
    preamble_record_path=None,
    preamble_record_sha=None,
    steady_path=None,
    max_unit_wall_s=MAX_UNIT_WALL_S,
    max_peak_ram_bytes=MAX_CONTAINER_PEAK_RAM_BYTES,
    max_unit_scratch_bytes=MAX_UNIT_SCRATCH_BYTES,
):
    """Compute pilot scores, absolute baseline, cost check, and verdict directly from verified files and write pilot_receipt.json."""
    out = Path(out)
    plan_doc, plan_sha, _, sites, dies, _ = load_plan(
        out, p0_sha=p0_sha, d_sha=d_sha, preamble_slots=preamble_slots, step_slots=step_slots
    )
    freeze_doc, freeze_sha, full_plant, reduced_plant, _ = load_freeze(out, p0_sha=p0_sha, d_sha=d_sha)
    record = json.loads((out / RECORD_FILE).read_bytes())
    rec_key = record.get("key", {})
    if (
        rec_key.get("plan_sha256") != plan_sha
        or rec_key.get("freeze_sha256") != freeze_sha
        or rec_key.get("plants_sha256") != freeze_doc["plants_sha256"]
    ):
        raise ValueError("record.json key does not match current plan.json and freeze.json")
    units_rec = record.get("units", {})
    if not units_rec:
        raise ValueError("record.json has no completed units")
    for name in PILOT_UNITS:
        if name not in units_rec or units_rec[name].get("state") != "done":
            raise ValueError(f"pilot unit {name!r} is not completed")

    ref_temps = verify_unit_output(out, "ref", plan_doc["units"]["ref"], units_rec["ref"], sites, dies)
    d4_temps = verify_unit_output(out, "d4", plan_doc["units"]["d4"], units_rec["d4"], sites, dies)
    preamble_rows = plan_doc["preamble_slots"] * GRID.m
    if preamble_rows <= 0 or ref_temps.size == 0 or d4_temps.size == 0:
        raise ValueError("pilot preamble rows and site arrays must be non-empty")

    preamble_exact = bool(np.array_equal(d4_temps[:preamble_rows], ref_temps[:preamble_rows]))
    response_r = deck_score.response(d4_temps, ref_temps, plan_doc["ambient_K"])
    q4 = plan_doc["units"]["d4"]["q_W"]
    scored = deck_score.score(response_r[:, :, None], [q4], (4,), full_plant, reduced_plant)

    steady, handoff, preamble_sha, steady_sha = _load_preamble_baseline(
        plan_doc,
        sites,
        preamble_record_path=preamble_record_path,
        preamble_record_sha=preamble_record_sha,
        steady_path=steady_path,
    )
    absolute = deck_score.absolute_check(ref_temps, steady, handoff)
    cost_ok, cost_summary = _pilot_cost_summary(
        record,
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
        "ref_site_sha256": units_rec["ref"]["site_sha256"],
        "d4_site_sha256": units_rec["d4"]["site_sha256"],
        "preamble_record_sha256": preamble_sha,
        "steady_sha256": steady_sha,
        "preamble_rows": preamble_rows,
        "preamble_exact": preamble_exact,
        "verdict": verdict,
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
        "scored": _json_safe(scored),
        "absolute": _json_safe(absolute),
    }
    write_json_atomic(receipt, out / PILOT_RECEIPT_FILE)
    return receipt


def verify_pilot_receipt(out, plan_doc, plan_sha, freeze_doc, freeze_sha, units_rec, sites, dies):
    """Require a passing pilot receipt bound to plan, freeze, ref/d4 hashes, recomputed verdict, and exact raw preamble rows."""
    out = Path(out)
    receipt_path = out / PILOT_RECEIPT_FILE
    if not receipt_path.is_file():
        raise ValueError("pilot receipt required before solving non-pilot units; run --units ref,d4 and pilot-receipt first")
    receipt = json.loads(receipt_path.read_bytes())
    if not isinstance(receipt, dict) or not receipt or not plan_sha or not freeze_sha or not units_rec:
        raise ValueError("pilot receipt or unit inventory is empty")
    for name in PILOT_UNITS:
        if name not in units_rec or units_rec[name].get("state") != "done":
            raise ValueError(f"pilot unit {name!r} must be completed before solving non-pilot units")
    flags_ok = (
        receipt.get("pass") is True
        and receipt.get("preamble_exact") is True
        and receipt.get("deck_pass") is True
        and receipt.get("absolute_pass") is True
        and receipt.get("cost_ok") is True
        and receipt.get("measured_valid") is True
        and receipt.get("control_fails") is True
    )
    expected_verdict = deck_score.pilot_verdict(
        {"deck_pass": receipt.get("deck_pass") is True, "control_fails": receipt.get("control_fails") is True},
        {"pass": receipt.get("absolute_pass") is True},
        receipt.get("cost_ok") is True,
    )
    verdict = receipt.get("verdict")
    if (
        not flags_ok
        or not isinstance(verdict, dict)
        or verdict != expected_verdict
        or expected_verdict.get("proceed") is not True
        or receipt.get("plan_sha256") != plan_sha
        or receipt.get("freeze_sha256") != freeze_sha
        or receipt.get("plants_sha256") != freeze_doc["plants_sha256"]
        or receipt.get("ref_site_sha256") != units_rec["ref"].get("site_sha256")
        or receipt.get("d4_site_sha256") != units_rec["d4"].get("site_sha256")
    ):
        raise ValueError("pilot receipt failed veto or does not match current plan, freeze, and pilot outputs")
    ref_temps = verify_unit_output(out, "ref", plan_doc["units"]["ref"], units_rec["ref"], sites, dies)
    d4_temps = verify_unit_output(out, "d4", plan_doc["units"]["d4"], units_rec["d4"], sites, dies)
    preamble_rows = plan_doc["preamble_slots"] * GRID.m
    if preamble_rows <= 0 or ref_temps.size == 0 or d4_temps.size == 0:
        raise ValueError("pilot preamble rows and site arrays must be non-empty")
    if not np.array_equal(d4_temps[:preamble_rows], ref_temps[:preamble_rows]):
        raise ValueError("pilot raw preamble mismatch between d4 and ref")
    return receipt


def solve_code_pins(solve_code=SOLVE_CODE):
    this = Path(__file__).resolve()
    return {p: manifest.file_sha256(p) for p in (this, *(cost.ROOT / rel for rel in solve_code))}


def solve(
    out,
    units=None,
    *,
    p0_sha=None,
    d_sha=None,
    preamble_slots=None,
    step_slots=None,
    solve_code=SOLVE_CODE,
    peak_file=None,
):
    """Run selected step-deck units in the pinned G94 image with freeze pin, pilot veto, and atomic per-unit resume."""
    out = Path(out)
    selected = parse_units(units)
    plan_doc, plan_sha, unit_powers, sites, dies, bins = load_plan(
        out, p0_sha=p0_sha, d_sha=d_sha, preamble_slots=preamble_slots, step_slots=step_slots
    )
    freeze_doc, freeze_sha, _, _, _ = load_freeze(out, p0_sha=p0_sha, d_sha=d_sha)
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
        out / PLAN_FILE: plan_sha,
        out / LOADS_FILE: plan_doc["loads_sha256"],
        out / FREEZE_FILE: freeze_sha,
        out / PLANTS_FILE: freeze_doc["plants_sha256"],
        cost.STACK: stack_pin,
        **code_pins,
        **solver_pins,
    }
    truth.check_inputs(pins)

    key = {
        "plan_sha256": plan_sha,
        "loads_sha256": plan_doc["loads_sha256"],
        "freeze_sha256": freeze_sha,
        "plants_sha256": freeze_doc["plants_sha256"],
        "p0_sha256": plan_doc["p0_sha256"],
        "d_sha256": plan_doc["d_sha256"],
        "stack": stack.name,
        "ambient_K": stack.ambient_K,
        "dies": list(dies),
        "bins_yx": list(bins),
        "sites": sites.tolist(),
        "slot_s": GRID.dt,
        "step_s": GRID.step,
        "image_id_expected_at_launch": cost.IMAGE_ID,
        "ice_commit": cost.ICE_COMMIT,
        "inputs_sha256": {
            **truth.solver_hashes(pilot),
            **{p.relative_to(cost.ROOT).as_posix(): h for p, h in code_pins.items()},
            stack_rel: stack_pin,
        },
        "runtime": {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.machine()},
    }

    record_path = out / RECORD_FILE
    record = json.loads(record_path.read_bytes()) if record_path.exists() else {"key": key, "units": {}, "complete": False}
    units_rec = record["units"]
    if record["key"] != key or not units_rec.keys() <= set(UNIT_NAMES):
        raise ValueError("step-deck solve resume inputs or inventory changed")

    for name, unit in units_rec.items():
        if unit.get("state") == "done":
            verify_unit_output(out, name, plan_doc["units"][name], unit, sites, dies)

    if any(name not in PILOT_UNITS for name in selected):
        verify_pilot_receipt(out, plan_doc, plan_sha, freeze_doc, freeze_sha, units_rec, sites, dies)

    if record["complete"] is True:
        if set(units_rec) != set(UNIT_NAMES) or any(u["state"] != "done" for u in units_rec.values()):
            raise ValueError("step-deck completion marker disagrees with the units")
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
        write_json_atomic(record, record_path)

    checkpoint()
    for name in selected:
        planned = plan_doc["units"][name]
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
            "direction": planned["direction"],
            "q_W": planned["q_W"],
            "step_map_sha256": planned["step_map_sha256"],
            "load_top_sha256": planned["load_top_sha256"],
            "load_bot_sha256": planned["load_bot_sha256"],
        }
        units_rec[name] = unit
        checkpoint()

        total_slots = planned["total_slots"]
        preamble_rows = planned["preamble_slots"] * GRID.m
        print(
            f"{name} (q={planned['q_W']:+.3f} W): {planned['preamble_slots']} preamble + "
            f"{planned['step_slots']} step slots, {planned['planned_rows']} rows",
            flush=True,
        )
        unit_start = perf_counter()
        with TemporaryDirectory(prefix=f".scratch-{name}-", dir=out) as scratch:
            work = Path(scratch)
            try:
                temps, stage = cost.run_resolution(work, stack, sites, unit_powers[name], bins, total_slots, GRID, exe)
                truth.check_inputs(pins)
                file_name = f"{name}.npz"
                staged = work / file_name
                np.savez_compressed(
                    staged,
                    temperature_K=temps,
                    time_s=GRID.row_times(total_slots),
                    sites=sites,
                    dies=np.array(dies),
                    slot_sample_rows=preamble_rows + GRID.sample_rows(planned["step_slots"]),
                    preamble_rows=preamble_rows,
                    q_W=planned["q_W"],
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
                verify_unit_output(work, name, planned, candidate, sites, dies)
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
                # L86: write failure cost durably before TemporaryDirectory cleanup even when inputs drifted.
                checkpoint(verify_inputs=False)
                # Stop the batch immediately if pinned inputs drifted.
                truth.check_inputs(pins)
            else:
                checkpoint()

    all_done = set(units_rec) == set(UNIT_NAMES) and all(u["state"] == "done" for u in units_rec.values())
    if all_done:
        # Recheck every retained unit output hash before publishing complete=True.
        for name in UNIT_NAMES:
            verify_unit_output(out, name, plan_doc["units"][name], units_rec[name], sites, dies)
    record["complete"] = all_done
    checkpoint()
    if any(units_rec.get(n, {}).get("state") != "done" for n in selected):
        raise SystemExit("some step-deck units failed; resume with the same inputs and output directory")
    return record


def solve_main(out, units=None):
    import fcntl  # Linux-only lock inside the pinned G94 image.

    out = Path(out)
    if not (out / PLAN_FILE).is_file():
        raise FileNotFoundError(f"missing {out / PLAN_FILE}; run `deck.py plan {out}` on the host first")
    if not (out / FREEZE_FILE).is_file():
        raise FileNotFoundError(f"missing {out / FREEZE_FILE}; run `deck.py freeze {out}` on the host first")
    with (out / ".lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return solve(out, units)
