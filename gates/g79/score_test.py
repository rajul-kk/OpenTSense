"""G79 gated test scorer (gates/g79/registration.md): PASS / FAIL / INCONCLUSIVE into result.json.

Thin CLI reusing `gates/g79/dry/{floor,floor_v3,truth,deck_solve}` and `opentsense.estimate.{dynamic,trace,workload}`.
Loads the frozen v2 four-mode plant, the all-cal recipe (tau 40 ms, QS sigma 6 K) from floor-v3b by hash,
and completed truth-test site traces; scores seeds 71-80 with the registered decision rule and reports
per-program RMSE, NIS/NEES, L87 residuals, temperature-only arm, and Amendment 3 arms 1-2.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import argparse
import json
import platform
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from scipy import __version__ as scipy_version

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gates.g79.dry import cost, deck_solve, floor, floor_v3, truth
from gates.g84 import make_cases as g84
from opentsense import manifest
from opentsense.estimate.dynamic import KalmanEstimator, QuasiStaticEstimator
from opentsense.estimate.trace import sample_temperature
from opentsense.estimate.workload import g84_layout

GRID = floor.GRID
PREAMBLE_MS = 310
PREAMBLE_SLOTS = 620
HANDOFF_LIMIT_K = 0.05  # strict: error >= 0.05 K yields INCONCLUSIVE (registration.md)
TEST_SEEDS = tuple(range(71, 81))
RAIL_SWEEP_FRACS = (0.0, 0.01, 0.05, 0.10)  # Amendment 3 arm 1 (2% is the gated arm)
ORACLE_REGIONAL_FRACS = (0.0, 0.02)  # Amendment 3 arm 2
ZERO_NOISE_STD_W = 1e-6  # positive floor for dynamic._slots when frac == 0

# Pinned artifacts from gates/g79/registration.md (frozen before test).
FROZEN_DIR_DEFAULT = cost.ROOT / "gates/g79/runs/step-deck-v2"
FREEZE_SHA = "4bbd0ae4310c2eaa38dfea2702b26eae111ec8c1cd239a42642faab0aa4921be"
PLANTS_SHA = "32d273d5a0cc6ed5f72159fa8d17a810748343b07fc48211d9338ab10c5e0f99"
FLOOR_V3B_DEFAULT = cost.ROOT / "gates/g79/dry/record/floor-v3b.json"
FLOOR_V3B_SHA = "3379914889d20cd28df44080c28ffd25cc0480562d34429e3a091ced68e3fcd7"
PREAMBLE_STEADY_SHA = "7185a2e5470ad061678b54fc8d2d4e565a55fe97e937a24c1d8fe08459e6bf3c"
EXPECTED_RECIPE = {"kalman_tau_s": 0.04, "quasi_static_effective_sigma_K": 6.0}
EXPECTED_TEST_PROGRAMS = ("matmult-int", "md5sum", "nsichneu", "qrduino")


def _program_tag(program):
    return int.from_bytes(sha256(program.encode("ascii")).digest()[:8], "little")


def _paired_draws(signal, totals, program, seed):
    """Exact L56 child streams of floor.observations (temp + 2-die rail) plus an independent regional stream."""
    tag = _program_tag(program)
    temp_ss, rail_ss = np.random.SeedSequence([seed, tag]).spawn(2)
    temp_rng, rail_rng = np.random.default_rng(temp_ss), np.random.default_rng(rail_ss)
    Y = sample_temperature(signal, GRID, len(totals), floor.SENSOR_STD_K, temp_rng)
    z_rail = rail_rng.standard_normal(totals.shape)
    reg_ss = np.random.SeedSequence([seed, tag, 3]).spawn(1)[0]
    reg_rng = np.random.default_rng(reg_ss)
    return Y, z_rail, reg_rng


def build_regional_channel(power_ref):
    """Build exact 16-region G81b observation matrix R_reg (16, 2*n_bins) and reference from G84 layout."""
    with (
        np.load(cost.ROOT / "gates/g71/inputs/maps.npz", allow_pickle=False) as g71,
        np.load(cost.ROOT / "gates/g72/runs/main/maps.npz", allow_pickle=False) as tpu,
    ):
        active = g71["act3"].astype(bool)
        dark_W = float(g71["cpu_s0"][~active].sum())
        n_bins_side = 10
        layout = g84_layout(active, tpu["tpu_W1"], dark_W, g84.TPU_BLOCK_W, n_bins_side, g84.resample)
    n_bins = n_bins_side * n_bins_side
    active_bins = np.flatnonzero(layout.cpu_regions.sum(axis=0) > 0)
    m_mat = layout.cpu_regions[:, active_bins]
    m_inv = np.linalg.inv(m_mat)
    r_reg = np.zeros((len(active_bins), 2 * n_bins), dtype=np.float64)
    r_reg[:, n_bins + active_bins] = m_inv.T
    p0_bot = np.asarray(power_ref, dtype=np.float64)[n_bins:]
    reg_ref = (p0_bot[active_bins] - layout.dark_W[active_bins]) @ m_inv
    return {
        "active_bins": active_bins,
        "dark_active": layout.dark_W[active_bins].copy(),
        "m_inv": m_inv,
        "r_reg": r_reg,
        "reg_ref": reg_ref,
        "n_bins": n_bins,
    }


def _reconstruct_train_prior(freeze_doc):
    """Reconstruct train PowerPrior, P0, rail_ref, and stated 2% rail std from pinned dry traces."""
    _, _, _, _, _, dry_plan, dry_workloads = truth.load_batch()
    train = [p for p, u in dry_plan.items() if u["split"] == "train"]
    power = {p: np.column_stack([dry_workloads[p][0][d] for d in ("top", "bot")]) for p in train}
    n_bins = power[train[0]].shape[1] // 2
    rail_rows = np.kron(np.eye(2), np.ones((1, n_bins)))
    ref = truth.train_mean(dry_plan, dry_workloads)
    power_ref = np.concatenate([ref[d] for d in ("top", "bot")])
    if deck_solve.array_sha256(power_ref) != freeze_doc["p0_sha256"]:
        raise ValueError("reconstructed train P0 differs from frozen p0_sha256")
    P_train = np.vstack([power[p] for p in train])
    prior = floor.incremental_prior(P_train, power_ref, rail_rows)
    if deck_solve.array_sha256(prior.D) != freeze_doc["d_sha256"]:
        raise ValueError("reconstructed train basis D differs from frozen d_sha256")
    rail_ref = power_ref @ rail_rows.T
    stated = 0.02 * rail_ref
    return prior, power_ref, rail_rows, rail_ref, stated


def _summarize_reported_arm(alt_pairs, gated_pairs):
    """Summarize a reported-only arm: arm RMSE, Kalman-vs-QS within arm, and paired delta vs gated 2% rail."""
    vs_gated = {}
    for arm_key, rmse_key in (("kalman", "kalman_RMSE_W_per_bin"), ("quasi_static", "quasi_static_RMSE_W_per_bin")):
        paired_vs = {
            p: [floor.pair(g[rmse_key], a[rmse_key]) for g, a in zip(gated_pairs[p], alt_pairs[p], strict=True)]
            for p in gated_pairs
        }
        vs_gated[arm_key] = floor.summarize(paired_vs)
    return {
        "arm_rmse_summary": floor_v3._arm_rmse_summary(alt_pairs),
        "kalman_vs_qs_within_arm": floor.summarize(alt_pairs),
        "paired_reduction_vs_gated_rail_2pct": vs_gated,
    }


def score_core(
    plan,
    workloads,
    raw,
    ambient_K,
    full_plant,
    prior,
    power_ref,
    rail_rows,
    rail_ref,
    stated,
    sensor_ref,
    recipe,
    *,
    prefix=PREAMBLE_SLOTS,
    steady_K=None,
    regional_info=None,
    seeds=TEST_SEEDS,
    validity_issues=None,
):
    """Score test programs on the frozen plant/recipe; compute verdict, diagnostics, and reported-only arms."""
    issues = list(validity_issues or [])
    programs = list(plan)
    power = {p: np.column_stack([workloads[p][0][d] for d in ("top", "bot")]) for p in programs}
    n_bins = power[programs[0]].shape[1] // 2
    buried = slice(n_bins, None)
    power_ref = np.asarray(power_ref, dtype=np.float64)
    rail_ref = np.asarray(rail_ref, dtype=np.float64)
    stated = np.asarray(stated, dtype=np.float64)
    sensor_ref = np.asarray(sensor_ref, dtype=np.float64)

    # Check fixed top load, warm preamble handoff vs steady record (< 0.05 K), and build lagged signals.
    handoff_steady_err = {}
    handoff_sensor_dev = {}
    signals, clean, coeffs, projection = {}, {}, {}, {}
    handoff_row = prefix * GRID.m - 1
    for p in programs:
        if not np.allclose(power[p][:, :n_bins], power_ref[:n_bins], rtol=0, atol=1e-12):
            issues.append(f"{p}: top-die power differs from declared fixed top load")
        if steady_K is not None:
            err_k = float(np.max(np.abs(raw[p][handoff_row] - steady_K)))
            handoff_steady_err[p] = err_k
            if not np.isfinite(err_k) or err_k >= HANDOFF_LIMIT_K:
                issues.append(f"{p}: preamble handoff error {err_k:.6f} K >= {HANDOFF_LIMIT_K} K limit")
        start_lag, rows = floor.workload_signal(raw[p] - ambient_K, plan[p]["slots"], prefix)
        handoff_sensor_dev[p] = float(np.max(np.abs(start_lag - sensor_ref)))
        signals[p] = rows - sensor_ref
        clean[p] = sample_temperature(signals[p], GRID, plan[p]["slots"], 0, None)
        coeffs[p] = prior.coefficients(power[p] - power_ref)
        mask = floor.score_rows(len(power[p]))
        projection[p] = float(floor.rms((prior.powers(coeffs[p]) + power_ref - power[p])[mask, buried]))

    tau_s = float(recipe["kalman_tau_s"])
    qs_sigma = recipe["quasi_static_effective_sigma_K"]
    prior_kal = replace(prior, phi=float(np.exp(-GRID.dt / tau_s)))
    kal = KalmanEstimator(full_plant, prior_kal, floor.SENSOR_STD_K, rail_rows)
    qs = floor_v3.make_qs_estimator(full_plant, prior, qs_sigma, rail_rows)

    # Reported-only estimators (same frozen plant, prior, tau, qs_sigma).
    kal_tonly = KalmanEstimator(full_plant, prior_kal, floor.SENSOR_STD_K, rail_rows=None)
    qs_tonly = (
        None if qs_sigma == floor_v3.RAIL_ONLY_SIGMA
        else QuasiStaticEstimator(full_plant, prior, qs_sigma, rail_rows=None)
    )
    kal_reg, qs_reg = None, None
    if regional_info is not None:
        r_reg = regional_info["r_reg"]
        kal_reg = KalmanEstimator(full_plant, prior_kal, floor.SENSOR_STD_K, r_reg)
        qs_reg = floor_v3.make_qs_estimator(full_plant, prior, qs_sigma, r_reg)

    pairs = {p: [] for p in programs}
    nis_raw = {"kalman": {p: [] for p in programs}, "quasi_static": {p: [] for p in programs}}
    nees_raw = {"kalman": {p: [] for p in programs}, "quasi_static": {p: [] for p in programs}}
    obs_dim_by_prog = {"kalman": {}, "quasi_static": {}}
    parity_max_abs = {"kalman": 0.0, "quasi_static": 0.0}
    parity_max_rel = {"kalman": 0.0, "quasi_static": 0.0}
    parity_runs = {"kalman": 0, "quasi_static": 0}

    tonly_pairs = {p: [] for p in programs} if qs_tonly is not None else None
    rail_sweep_pairs = {f"{round(f * 100)}pct": {p: [] for p in programs} for f in RAIL_SWEEP_FRACS}
    reg_pairs = (
        {f"{round(f * 100)}pct": {p: [] for p in programs} for f in ORACLE_REGIONAL_FRACS}
        if regional_info is not None
        else None
    )

    for p in programs:
        totals = workloads[p][1]
        mask = floor.score_rows(len(power[p]))
        reg_true = None
        if regional_info is not None:
            bot_p = power[p][:, n_bins:]
            reg_true = (bot_p[:, regional_info["active_bins"]] - regional_info["dark_active"]) @ regional_info["m_inv"]
        for seed in seeds:
            obs = floor.observations(signals[p], totals, stated, p, seed, rail_ref=rail_ref)
            comp = floor.paired_scores(qs, kal, obs, power[p], buried, power_ref)
            pairs[p].append({"seed": seed, **comp})

            # NIS/NEES with parity assertion against estimator.run(*obs).
            k_nis, k_nees, k_par = floor_v3._run_arm_consistency(kal, obs, coeffs[p], mask)
            q_nis, q_nees, q_par = floor_v3._run_arm_consistency(qs, obs, coeffs[p], mask)
            nis_raw["kalman"][p].append(k_nis)
            nees_raw["kalman"][p].append(k_nees)
            nis_raw["quasi_static"][p].append(q_nis)
            nees_raw["quasi_static"][p].append(q_nees)
            obs_dim_by_prog["kalman"][p] = k_par["obs_dim"]
            obs_dim_by_prog["quasi_static"][p] = q_par["obs_dim"]
            for arm, par in (("kalman", k_par), ("quasi_static", q_par)):
                parity_max_abs[arm] = max(parity_max_abs[arm], par["max_abs_coeff_diff"])
                parity_max_rel[arm] = max(parity_max_rel[arm], par["max_rel_coeff_diff"])
                parity_runs[arm] += 1

            # Paired draws for reported-only arms (reusing the exact same temp & rail child streams).
            Y_draw, z_rail, reg_rng = _paired_draws(signals[p], totals, p, seed)
            if not np.array_equal(Y_draw, obs[0]):
                raise RuntimeError("temperature stream mismatch between gated and reported arms")

            if tonly_pairs is not None:
                tonly_pairs[p].append(floor.paired_scores(qs_tonly, kal_tonly, (Y_draw,), power[p], buried, power_ref))

            for frac in RAIL_SWEEP_FRACS:
                key = f"{round(frac * 100)}pct"
                rail_f = totals + frac * totals * z_rail - rail_ref
                std_f = np.maximum(frac * rail_ref, ZERO_NOISE_STD_W)
                obs_f = (Y_draw, rail_f, np.broadcast_to(std_f, totals.shape).copy())
                rail_sweep_pairs[key][p].append(floor.paired_scores(qs, kal, obs_f, power[p], buried, power_ref))

            if reg_pairs is not None and reg_true is not None:
                z_reg = reg_rng.standard_normal(reg_true.shape)
                for frac in ORACLE_REGIONAL_FRACS:
                    key = f"{round(frac * 100)}pct"
                    reg_obs = reg_true + frac * reg_true * z_reg - regional_info["reg_ref"]
                    std_reg = np.maximum(frac * regional_info["reg_ref"], ZERO_NOISE_STD_W)
                    obs_r = (Y_draw, reg_obs, np.broadcast_to(std_reg, reg_true.shape).copy())
                    reg_pairs[key][p].append(floor.paired_scores(qs_reg, kal_reg, obs_r, power[p], buried, power_ref))

    summary = floor.summarize(pairs)
    arm_rmse = floor_v3._arm_rmse_summary(pairs)
    n_seeds = len(seeds)
    coeff_dim = len(prior.mu)
    consistency = {
        arm: {
            "nis": floor_v3._summarize_chi2_by_dim(nis_raw[arm], obs_dim_by_prog[arm], n_seeds),
            "nees": floor_v3._summarize_chi2(nees_raw[arm], coeff_dim, n_seeds),
        }
        for arm in ("kalman", "quasi_static")
    }
    consistency["parity_check"] = {
        "rtol": floor_v3.PARITY_RTOL,
        "atol": floor_v3.PARITY_ATOL,
        "passed": True,
        "by_arm": {
            arm: {
                "checked_runs": parity_runs[arm],
                "max_abs_coeff_diff": parity_max_abs[arm],
                "max_rel_coeff_diff": parity_max_rel[arm],
            }
            for arm in ("kalman", "quasi_static")
        },
    }
    test_resid = floor_v3.cal_residual_diagnostics(full_plant, coeffs, clean, programs)
    pred_rmse = {p: float(floor.rms(full_plant.simulate(coeffs[p]) - clean[p])) for p in programs}

    if issues:
        verdict = "INCONCLUSIVE"
    elif summary["clears_dry_10pct_rule"]:
        verdict = "PASS"
    else:
        verdict = "FAIL"

    reported_only = {
        "temperature_only": (
            _summarize_reported_arm(tonly_pairs, pairs)
            if tonly_pairs is not None
            else {"available": False, "reason": "quasi-static recipe is rail-only"}
        ),
        "amendment3_arm1_rail_noise_sweep": {
            k: _summarize_reported_arm(p_map, pairs) for k, p_map in rail_sweep_pairs.items()
        },
        "amendment3_arm2_oracle_regional": (
            {k: _summarize_reported_arm(p_map, pairs) for k, p_map in reg_pairs.items()}
            if reg_pairs is not None
            else {"available": False, "reason": "regional layout not provided"}
        ),
    }

    return {
        "gate": "G79",
        "protocol": "gates/g79/registration.md",
        "verdict": verdict,
        "validity": {
            "pass": len(issues) == 0,
            "issues": issues,
            "handoff_limit_K_strict": HANDOFF_LIMIT_K,
            "handoff_max_abs_error_vs_steady_K_by_program": handoff_steady_err,
            "handoff_sensor_max_deviation_K_by_program": handoff_sensor_dev,
        },
        "recipe": dict(recipe),
        "seeds": list(seeds),
        "programs": programs,
        "scored_slots_by_program": {p: int(floor.score_rows(len(power[p])).sum()) for p in programs},
        "basis_projection_RMSE_W_per_buried_bin": projection,
        "plant_prediction_RMSE_K_by_program": pred_rmse,
        "gated_comparison": {
            "arm_rmse_summary": arm_rmse,
            "summary": summary,
            "pairs_by_program": pairs,
        },
        "diagnostics": {
            "filter_consistency": consistency,
            "test_residual": test_resid,
        },
        "reported_only": reported_only,
    }


def score_test(
    truth_test_dir,
    out_path,
    *,
    frozen_dir=FROZEN_DIR_DEFAULT,
    floor_v3b_path=FLOOR_V3B_DEFAULT,
    traces_dir=truth.TRACES_TEST,
    steady_path=deck_solve.PREAMBLE_STEADY_PATH,
    expected_freeze_sha=FREEZE_SHA,
    expected_plants_sha=PLANTS_SHA,
    expected_floor_v3b_sha=FLOOR_V3B_SHA,
    expected_steady_sha=PREAMBLE_STEADY_SHA,
):
    """Authenticate all pinned inputs and truth-test, run gated scoring, and write result.json atomically."""
    out_path = Path(out_path)
    if out_path.exists():
        raise FileExistsError(out_path)
    start = perf_counter()
    truth_test_dir = Path(truth_test_dir)
    frozen_dir = Path(frozen_dir)
    floor_v3b_path = Path(floor_v3b_path)
    steady_path = Path(steady_path)

    validity_issues = []
    pins = {}

    # 1. Analytic control (registration.md: failed control -> INCONCLUSIVE).
    analytic = None
    try:
        analytic = floor.analytic_check()
    except (ValueError, RuntimeError) as exc:
        validity_issues.append(f"analytic_control: {exc}")

    # 2. Frozen v2 plant (deck_solve.load_freeze + registration pins).
    freeze_doc = full_plant = sensor_ref = None
    try:
        freeze_doc, freeze_sha, full_plant, _, sensor_ref = deck_solve.load_freeze(frozen_dir)
        if freeze_sha != expected_freeze_sha:
            validity_issues.append(f"freeze.json sha {freeze_sha} != pinned {expected_freeze_sha}")
        if freeze_doc.get("plants_sha256") != expected_plants_sha:
            validity_issues.append(f"plants.npz sha {freeze_doc.get('plants_sha256')} != pinned {expected_plants_sha}")
        if freeze_doc.get("preamble_slots") != PREAMBLE_SLOTS:
            validity_issues.append(f"frozen preamble_slots {freeze_doc.get('preamble_slots')} != {PREAMBLE_SLOTS}")
        pins[frozen_dir / deck_solve.FREEZE_FILE] = freeze_sha
        pins[frozen_dir / deck_solve.PLANTS_FILE] = freeze_doc["plants_sha256"]
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        validity_issues.append(f"frozen plant: {exc}")

    # 3. Floor-v3b record by hash -> all-cal recipe (tau 40 ms, QS sigma 6 K).
    recipe = None
    try:
        v3b_bytes = truth.read_pinned(floor_v3b_path, expected_floor_v3b_sha)
        v3b_doc = json.loads(v3b_bytes)
        pins[floor_v3b_path] = expected_floor_v3b_sha
        if v3b_doc.get("complete") is not True or v3b_doc.get("adequacy", {}).get("pass") is not True:
            validity_issues.append("floor-v3b record is incomplete or failed adequacy")
        recipe = v3b_doc.get("recipe_selected_on_all_cal")
        if recipe != EXPECTED_RECIPE:
            validity_issues.append(f"floor-v3b all-cal recipe {recipe!r} != expected {EXPECTED_RECIPE!r}")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        validity_issues.append(f"floor-v3b record: {exc}")

    # 4. Pinned warm steady record for the < 0.05 K handoff check.
    steady_K = None
    try:
        truth.read_pinned(steady_path, expected_steady_sha)
        steady_K = np.asarray(np.load(steady_path, allow_pickle=False), dtype=np.float64).reshape(-1)
        if steady_K.shape != (16,) or not np.all(np.isfinite(steady_K)):
            validity_issues.append(f"steady.npy invalid shape {steady_K.shape} or nonfinite")
            steady_K = None
        else:
            pins[steady_path] = expected_steady_sha
    except (OSError, ValueError) as exc:
        validity_issues.append(f"warm steady baseline: {exc}")

    # 5. Reconstruct train prior/basis and authenticate test truth.
    prior = power_ref = rail_rows = rail_ref = stated = None
    if freeze_doc is not None:
        try:
            prior, power_ref, rail_rows, rail_ref, stated = _reconstruct_train_prior(freeze_doc)
        except (OSError, ValueError, KeyError) as exc:
            validity_issues.append(f"train prior reconstruction: {exc}")

    plan = workloads = raw = ambient_K = None
    try:
        pilot, t_pins, stack, sites, bins, plan, workloads = truth.load_test_batch(traces_dir)
        if tuple(sorted(plan)) != EXPECTED_TEST_PROGRAMS:
            validity_issues.append(f"test programs {sorted(plan)} != {list(EXPECTED_TEST_PROGRAMS)}")
        t_pins.update(truth.code_pins(pilot))
        prefix, mean = truth.warm_start_from_preamble(t_pins, PREAMBLE_MS)
        if prefix != PREAMBLE_SLOTS:  # score_core splits handoff and scored slots at PREAMBLE_SLOTS
            raise ValueError(f"truth preamble {prefix} slots != registered {PREAMBLE_SLOTS}")
        rec_path = truth_test_dir / "record.json"
        rec_bytes = rec_path.read_bytes()
        rec = json.loads(rec_bytes)
        key, units = rec.get("key", {}), rec.get("units", {})
        dies = tuple(d.name for d in stack.dies)
        expected_key = truth.batch_key(pilot, t_pins, stack, sites, bins, plan, prefix, mean, rec_bytes)
        if (rec.get("complete") is not True or set(units) != set(plan)
                or key != {**expected_key, "runtime": key.get("runtime")} or not key.get("runtime")
                or dies != ("top", "bot")):
            validity_issues.append("truth-test record is incomplete or key/pins differ from test plan")
        else:
            raw = {p: truth.read_unit(truth_test_dir, p, plan[p], units[p], sites, dies, prefix) for p in plan}
            t_pins[rec_path] = sha256(rec_bytes).hexdigest()
            t_pins.update({truth_test_dir / u["site_file"]: u["site_sha256"] for u in units.values()})
            truth.check_inputs(t_pins)
            pins.update(t_pins)
            ambient_K = stack.ambient_K
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        validity_issues.append(f"truth-test load: {exc}")

    if any(x is None for x in (full_plant, prior, recipe, plan, workloads, raw, sensor_ref, ambient_K)):
        result = {
            "gate": "G79",
            "protocol": "gates/g79/registration.md",
            "verdict": "INCONCLUSIVE",
            "validity": {"pass": False, "issues": validity_issues},
            "analytic_control": analytic,
            "gated_comparison": None,
            "diagnostics": None,
            "reported_only": None,
        }
    else:
        regional_info = build_regional_channel(power_ref)
        result = score_core(
            plan, workloads, raw, ambient_K, full_plant, prior, power_ref, rail_rows, rail_ref,
            stated, sensor_ref, recipe, prefix=PREAMBLE_SLOTS, steady_K=steady_K,
            regional_info=regional_info, seeds=TEST_SEEDS, validity_issues=validity_issues,
        )
        result["analytic_control"] = analytic

    this = Path(__file__).resolve()
    pins.update({
        p: manifest.file_sha256(p)
        for p in (this, Path(floor.__file__).resolve(), Path(floor_v3.__file__).resolve(),
                  cost.ROOT / "opentsense/estimate/dynamic.py")
    })
    result["wall_s"] = perf_counter() - start
    result["inputs_sha256"] = {str(p): h for p, h in pins.items()}
    result["runtime"] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy_version,
        "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
    }
    result["complete"] = True

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".score-test-", dir=out_path.parent) as scratch:
        staged = Path(scratch) / out_path.name
        staged.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        os.link(staged, out_path)
    summary_out = {
        "verdict": result["verdict"],
        "validity_pass": result["validity"]["pass"],
        "wall_s": round(result["wall_s"], 2),
    }
    if result.get("gated_comparison"):
        nf = result["gated_comparison"]["summary"]
        summary_out["mean_reduction_pct"] = nf["mean_reduction_pct"]
        summary_out["lower_95_pct_program_bootstrap"] = nf["lower_95_pct_program_bootstrap"]
    print(json.dumps(summary_out, indent=2))
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("truth_test", type=Path, help="completed gates/g79/runs/truth-test directory")
    ap.add_argument("out", type=Path, help="new output result.json path (never overwrites)")
    ap.add_argument("--frozen-dir", type=Path, default=FROZEN_DIR_DEFAULT)
    ap.add_argument("--floor-v3b", type=Path, default=FLOOR_V3B_DEFAULT)
    ap.add_argument("--traces-dir", type=Path, default=truth.TRACES_TEST)
    cli = ap.parse_args()
    score_test(
        cli.truth_test,
        cli.out,
        frozen_dir=cli.frozen_dir,
        floor_v3b_path=cli.floor_v3b,
        traces_dir=cli.traces_dir,
    )
