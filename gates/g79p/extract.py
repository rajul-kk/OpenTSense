"""G79p: per-window signal-toggle extractor and OpenSTA region-power label builder.

Thin CLI wrapping `opentsense.power.vcdtoggle` and `opentsense.power.maps`.
Splits come from G84 (`gates/g84/dry/cases.json`, fingerprinted against
`gates/g84/record/result.json::case_set.sha256`). Test programs are refused unless
`--sealed <registration_sha256>` matches the registration file.

Usage:
    python gates/g79p/extract.py --out <dir> [--splits train,cal] [--programs p1,p2]
                                 [--max-windows N] [--sealed <sha256>]
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.g81b.windows import LEN as WINDOW_CYCLES
from opentsense import manifest
from opentsense.power import maps, vcdtoggle

try:
    import psutil
except ImportError:
    psutil = None

try:
    import resource
except ImportError:
    resource = None

# Same 4x4 -> 2x2 quadrant mapping as gates/g81b/evaluate.py (which cannot be imported
# directly because it executes sys.argv[1] at module level).
QUAD = tuple(tuple((iy // 2) * 2 + ix // 2 for ix in range(4)) for iy in range(4))
DEFAULT_G84_CASES = ROOT / "gates/g84/dry/cases.json"
DEFAULT_G84_RECORD = ROOT / "gates/g84/record/result.json"
DEFAULT_G81B_RUN = ROOT / "gates/g81b/runs/main"
DEFAULT_G81B_RECORD = ROOT / "gates/g81b/record/result.json"
DEFAULT_LOCATIONS = ROOT / "gates/g72/runs/main/power/ibex_loc.csv"
DEFAULT_REGISTRATION = ROOT / "gates/g79p/registration.md"
# 20/339 train+cal G81b OpenSTA reports have 8-digit print-rounding differences between
# 1.03e-6 and 1.42e-6 (tarfind/w016.txt); match gates/g79/dry/traces.py's 2e-6 tolerance.
DEFAULT_TOTAL_RTOL = 2e-6
_TOTAL_RE = re.compile(
    rf"^Total\s+({maps.NUM})\s+({maps.NUM})\s+({maps.NUM})\s+({maps.NUM})",
    re.MULTILINE,
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def peak_rss_bytes() -> int | None:
    if psutil is not None:
        mi = psutil.Process().memory_info()
        return int(getattr(mi, "peak_wset", mi.rss))
    if resource is not None:
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(rss if sys.platform == "darwin" else rss * 1024)
    return None


def _write_json_atomic(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes((json.dumps(obj, indent=2, allow_nan=False) + "\n").encode("utf-8"))
    os.replace(tmp, path)


def _write_npz_atomic(path: Path, **arrays) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.npz")
    np.savez_compressed(tmp, **arrays)
    os.replace(tmp, path)


def load_verified_splits(cases_path: Path, record_path: Path) -> tuple[dict[str, list[str]], str]:
    """Load G84 program splits after checking the fingerprint against G84's record."""
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    case_sha = cases.get("sha256")
    rec_sha = record.get("case_set", {}).get("sha256")
    if not case_sha or case_sha != rec_sha:
        raise ValueError(f"G84 split fingerprint mismatch: cases={case_sha!r}, record={rec_sha!r}")
    splits = cases.get("programs_by_split")
    if not isinstance(splits, dict) or set(splits) != {"train", "cal", "test"}:
        raise ValueError(f"invalid programs_by_split in {cases_path}")
    all_progs = [p for group in splits.values() for p in group]
    if len(all_progs) != len(set(all_progs)) or any(not v for v in splits.values()):
        raise ValueError(f"empty or duplicate programs in {cases_path}")
    return {k: list(v) for k, v in splits.items()}, str(case_sha)


def select_programs(
    splits: dict[str, list[str]],
    requested_splits: list[str],
    requested_programs: list[str] | None,
    sealed_sha: str | None,
    registration_path: Path,
) -> list[tuple[str, str]]:
    """Resolve (program, split) pairs and enforce the sealed test-split guard."""
    valid_splits = set(splits)
    for sp in requested_splits:
        if sp not in valid_splits:
            raise ValueError(f"unknown split {sp!r}; expected subset of {sorted(valid_splits)}")

    prog_to_split = {p: sp for sp, progs in splits.items() for p in progs}
    if requested_programs is not None:
        selected: list[tuple[str, str]] = []
        seen = set()
        for p in requested_programs:
            if p not in prog_to_split:
                raise ValueError(f"unknown program {p!r}; not in G84 splits")
            sp = prog_to_split[p]
            if sp not in requested_splits and sp != "test":
                raise ValueError(f"program {p!r} belongs to split {sp!r}, not in --splits {requested_splits}")
            if p not in seen:
                seen.add(p)
                selected.append((p, sp))
    else:
        selected = [(p, sp) for sp in requested_splits for p in splits[sp]]

    touches_test = ("test" in requested_splits) or any(sp == "test" for _, sp in selected)
    if touches_test:
        if not sealed_sha:
            raise PermissionError("refusing test-split programs without --sealed <registration sha256>")
        if not _SHA256_RE.match(sealed_sha):
            raise ValueError(f"--sealed must be a 64-char lowercase hex SHA-256, got {sealed_sha!r}")
        if not registration_path.is_file():
            raise PermissionError(f"refusing --sealed: registration file does not exist: {registration_path}")
        actual_sha = manifest.file_sha256(str(registration_path))
        if actual_sha != sealed_sha:
            raise PermissionError(
                f"refusing --sealed: {registration_path} SHA-256 {actual_sha} != --sealed {sealed_sha}"
            )
    return selected


def parse_power_label(power_path: Path, box, pos, *, total_rtol: float) -> dict:
    """Extract 4x4 region, 2x2 quadrant, and total power labels with A2 checks."""
    txt = power_path.read_text(encoding="utf-8", errors="replace")
    m = _TOTAL_RE.search(txt)
    if m is None:
        raise ValueError(f"{power_path}: missing OpenSTA 'Total' power line")
    group_W = [float(m.group(i)) for i in range(1, 5)]
    total_W = group_W[3]
    if not (math.isfinite(total_W) and total_W > 0.0):
        raise ValueError(f"{power_path}: invalid OpenSTA Total power {total_W!r}")

    ann = maps.read_annotation(str(power_path))
    if ann is None or (ann[0] + ann[1]) <= 0:
        raise ValueError(f"{power_path}: missing OpenSTA activity annotation summary")
    ann_frac = ann[0] / (ann[0] + ann[1])
    if ann_frac < 0.99:
        raise ValueError(f"{power_path}: annotation fraction {ann_frac:.4f} < 0.99")

    inst, read_total = maps.read_power(str(power_path))
    if read_total is None or not math.isclose(read_total, total_W, rel_tol=0.0, abs_tol=0.0):
        raise ValueError(f"{power_path}: maps.read_power total {read_total!r} != Total line {total_W!r}")
    if not inst:
        raise ValueError(f"{power_path}: zero per-instance power rows")

    regions, missing = maps.tile_map(inst, box, pos, (4, 4), col=3)
    placed_sum_W = float(regions.sum())
    rel_diff = abs(placed_sum_W - total_W) / total_W
    if not math.isfinite(rel_diff) or rel_diff > total_rtol:
        raise ValueError(
            f"{power_path}: placed instance sum {placed_sum_W:.10e} W differs from "
            f"Total {total_W:.10e} W by rel {rel_diff:.3e} > {total_rtol:.3e}"
        )

    quadrants = np.zeros((2, 2), dtype=np.float64)
    for iy in range(4):
        for ix in range(4):
            q = QUAD[iy][ix]
            quadrants[q // 2, q % 2] += regions[iy, ix]

    return {
        "regions_4x4_W": regions.tolist(),
        "quadrants_2x2_W": quadrants.tolist(),
        "total_W": total_W,
        "placed_sum_W": placed_sum_W,
        "group_W": {
            "internal": group_W[0],
            "switching": group_W[1],
            "leakage": group_W[2],
            "total": group_W[3],
        },
        "total_rel_diff": float(rel_diff),
        "placed_instances": len(inst) - missing,
        "missing_instances": int(missing),
        "annotated_pins": int(ann[0]),
        "unannotated_pins": int(ann[1]),
    }


def _read_window_starts(path: Path) -> list[int]:
    starts = [int(tok) for tok in path.read_text(encoding="utf-8").split()]
    if not starts:
        raise ValueError(f"{path}: empty window start list")
    for idx, cyc in enumerate(starts):
        if cyc < 0 or cyc % WINDOW_CYCLES != 0:
            raise ValueError(f"{path}: window {idx} start cycle {cyc} not a non-negative multiple of {WINDOW_CYCLES}")
        if idx > 0 and cyc - starts[idx - 1] < WINDOW_CYCLES:
            raise ValueError(f"{path}: overlapping or unsorted window starts at index {idx}")
    return starts


def _signal_table_sha(signals: list[vcdtoggle.SignalEntry]) -> str:
    h = hashlib.sha256()
    h.update(b"index\tid_code\tname\talias_count\n")
    for i, sig in enumerate(signals):
        h.update(f"{i}\t{sig.id_code}\t{sig.name}\t{sig.alias_count}\n".encode())
    return h.hexdigest()


def _try_load_cached_window(
    meta_path: Path,
    npz_path: Path,
    *,
    vcd_sha: str,
    power_sha: str,
    loc_sha: str,
    expected_sig_sha: str | None,
    expected_missing: int | None,
    total_rtol: float,
    start_cycle: int,
):
    if not (meta_path.is_file() and npz_path.is_file()):
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not meta.get("complete"):
        return None
    if (
        meta.get("vcd_sha256") != vcd_sha
        or meta.get("power_sha256") != power_sha
        or meta.get("locations_sha256") != loc_sha
        or meta.get("start_cycle") != start_cycle
    ):
        return None
    if expected_sig_sha is not None and meta.get("signal_table_sha256") != expected_sig_sha:
        return None
    label = meta.get("label")
    if not isinstance(label, dict):
        return None
    if expected_missing is not None and label.get("missing_instances") != expected_missing:
        return None
    if float(label.get("total_rel_diff", math.inf)) > total_rtol:
        return None
    try:
        with np.load(npz_path, allow_pickle=False) as arr:
            toggles = arr["toggles"].astype(np.uint32, copy=True)
            xz = arr["xz_toggles"].astype(np.uint32, copy=True)
    except (OSError, KeyError, ValueError):
        return None
    if toggles.ndim != 1 or xz.shape != toggles.shape:
        return None
    return meta, toggles, xz


def run_extraction(
    out_dir: Path,
    *,
    splits_arg: list[str],
    programs_arg: list[str] | None = None,
    max_windows: int | None = None,
    sealed_sha: str | None = None,
    total_rtol: float = DEFAULT_TOTAL_RTOL,
    g84_cases_path: Path = DEFAULT_G84_CASES,
    g84_record_path: Path = DEFAULT_G84_RECORD,
    g81b_run_dir: Path = DEFAULT_G81B_RUN,
    g81b_record_path: Path | None = DEFAULT_G81B_RECORD,
    locations_path: Path = DEFAULT_LOCATIONS,
    registration_path: Path = DEFAULT_REGISTRATION,
) -> tuple[int, dict]:
    """Run G79p extraction with per-window resume and failure isolation."""
    t0 = time.perf_counter()
    if max_windows is not None and max_windows < 1:
        raise ValueError("--max-windows must be >= 1")
    if not (math.isfinite(total_rtol) and total_rtol > 0.0):
        raise ValueError(f"--total-rtol must be finite positive, got {total_rtol!r}")

    splits, split_fingerprint = load_verified_splits(g84_cases_path, g84_record_path)
    selected = select_programs(splits, splits_arg, programs_arg, sealed_sha, registration_path)

    out_dir.mkdir(parents=True, exist_ok=True)
    inputs_sha: dict[str, str] = {
        str(g84_cases_path): manifest.file_sha256(str(g84_cases_path)),
        str(g84_record_path): manifest.file_sha256(str(g84_record_path)),
        str(locations_path): manifest.file_sha256(str(locations_path)),
    }
    if sealed_sha is not None and registration_path.is_file():
        inputs_sha[str(registration_path)] = sealed_sha

    g81b_record = None
    if g81b_record_path is not None and g81b_record_path.is_file():
        g81b_record = json.loads(g81b_record_path.read_text(encoding="utf-8"))
        inputs_sha[str(g81b_record_path)] = manifest.file_sha256(str(g81b_record_path))

    loc_sha = inputs_sha[str(locations_path)]
    box, pos = maps.read_locations(str(locations_path))

    signals_path = out_dir / "signals.tsv"
    signals: list[vcdtoggle.SignalEntry] | None = None
    sig_sha: str | None = None
    if signals_path.is_file():
        signals = vcdtoggle.read_signals_tsv(signals_path)
        sig_sha = manifest.file_sha256(str(signals_path))

    expected_missing: int | None = None
    failures: list[dict] = []
    labels_out: dict = {
        "units": {"power": "W", "grid": "4x4 row-major from lower edge", "quadrants": "2x2 QUAD"},
        "split_fingerprint": split_fingerprint,
        "programs": {},
    }
    program_summaries: dict[str, dict] = {}
    outputs_sha: dict[str, str] = {}

    for prog, split_name in selected:
        win_file = g81b_run_dir / "windows" / f"{prog}.txt"
        if not win_file.is_file():
            failures.append({"program": prog, "window_index": None, "start_cycle": None, "error": f"missing {win_file}"})
            continue
        inputs_sha[str(win_file)] = manifest.file_sha256(str(win_file))
        starts = _read_window_starts(win_file)
        full_window_count = len(starts)
        if max_windows is not None:
            starts = starts[:max_windows]

        prog_dir = g81b_run_dir / prog
        win_cache_dir = out_dir / "windows" / prog
        prog_toggles: list[np.ndarray] = []
        prog_xz: list[np.ndarray] = []
        prog_win_indices: list[int] = []
        prog_start_cycles: list[int] = []
        prog_labels: list[dict] = []
        n_skipped = 0
        n_failed = 0

        for w_idx, start_cycle in enumerate(starts):
            vcd_path = prog_dir / f"w{w_idx:03d}.vcd"
            power_path = prog_dir / "power" / f"w{w_idx:03d}.txt"
            meta_path = win_cache_dir / f"w{w_idx:03d}.json"
            npz_path = win_cache_dir / f"w{w_idx:03d}.npz"
            try:
                if not vcd_path.is_file():
                    raise FileNotFoundError(f"missing VCD: {vcd_path}")
                if not power_path.is_file():
                    raise FileNotFoundError(f"missing OpenSTA report: {power_path}")
                vcd_sha = manifest.file_sha256(str(vcd_path))
                power_sha = manifest.file_sha256(str(power_path))
                inputs_sha[str(vcd_path)] = vcd_sha
                inputs_sha[str(power_path)] = power_sha

                cached = _try_load_cached_window(
                    meta_path,
                    npz_path,
                    vcd_sha=vcd_sha,
                    power_sha=power_sha,
                    loc_sha=loc_sha,
                    expected_sig_sha=sig_sha,
                    expected_missing=expected_missing,
                    total_rtol=total_rtol,
                    start_cycle=start_cycle,
                )
                if cached is not None and signals is not None:
                    meta, toggles, xz = cached
                    label = meta["label"]
                    if expected_missing is None:
                        expected_missing = int(label["missing_instances"])
                    n_skipped += 1
                else:
                    win_signals = vcdtoggle.parse_vcd_header(vcd_path)
                    if not win_signals:
                        raise ValueError(f"{vcd_path}: zero 1-bit signals under tb.dut")
                    win_sig_sha = _signal_table_sha(win_signals)
                    if signals is None:
                        signals = win_signals
                        vcdtoggle.write_signals_tsv(signals_path, signals)
                        sig_sha = manifest.file_sha256(str(signals_path))
                        if sig_sha != win_sig_sha:
                            raise RuntimeError("signals.tsv digest mismatch after write")
                    elif win_signals != signals:
                        raise ValueError(
                            f"{vcd_path}: VCD tb.dut header differs from established signal table "
                            f"({len(win_signals)} vs {len(signals)} signals)"
                        )

                    label = parse_power_label(power_path, box, pos, total_rtol=total_rtol)
                    if expected_missing is None:
                        expected_missing = int(label["missing_instances"])
                    elif int(label["missing_instances"]) != expected_missing:
                        raise ValueError(
                            f"{power_path}: missing_instances={label['missing_instances']} "
                            f"differs from expected {expected_missing}"
                        )

                    toggles, xz = vcdtoggle.count_toggles(vcd_path, signals)
                    _write_npz_atomic(npz_path, toggles=toggles, xz_toggles=xz)
                    meta = {
                        "program": prog,
                        "split": split_name,
                        "window_index": w_idx,
                        "start_cycle": start_cycle,
                        "vcd_sha256": vcd_sha,
                        "power_sha256": power_sha,
                        "locations_sha256": loc_sha,
                        "signal_table_sha256": sig_sha,
                        "toggling_signals": int(np.count_nonzero(toggles)),
                        "total_toggles": int(toggles.sum(dtype=np.uint64)),
                        "xz_changes": int(xz.sum(dtype=np.uint64)),
                        "label": label,
                        "complete": True,
                    }
                    _write_json_atomic(meta, meta_path)

                outputs_sha[meta_path.relative_to(out_dir).as_posix()] = manifest.file_sha256(str(meta_path))
                outputs_sha[npz_path.relative_to(out_dir).as_posix()] = manifest.file_sha256(str(npz_path))
                prog_toggles.append(toggles)
                prog_xz.append(xz)
                prog_win_indices.append(w_idx)
                prog_start_cycles.append(start_cycle)
                prog_labels.append(
                    {
                        "program": prog,
                        "split": split_name,
                        "window_index": w_idx,
                        "start_cycle": start_cycle,
                        **label,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - per-window failure isolation (A16/A17)
                n_failed += 1
                failures.append(
                    {
                        "program": prog,
                        "window_index": w_idx,
                        "start_cycle": start_cycle,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

        g81b_share_match = None
        if n_failed == 0 and prog_labels and len(prog_labels) == full_window_count and g81b_record is not None:
            rec_prog = g81b_record.get("programs", {}).get(prog)
            if rec_prog and rec_prog.get("region_share") is not None:
                reg_sum = np.sum([w["regions_4x4_W"] for w in prog_labels], axis=0)
                got_share = (reg_sum / reg_sum.sum()).round(4).tolist()
                if got_share != rec_prog["region_share"]:
                    n_failed += 1
                    g81b_share_match = False
                    failures.append(
                        {
                            "program": prog,
                            "window_index": None,
                            "start_cycle": None,
                            "error": f"region_share {got_share} != g81b record {rec_prog['region_share']}",
                        }
                    )
                else:
                    g81b_share_match = True

        npz_rel = None
        if n_failed == 0 and prog_toggles:
            tog_mat = np.stack(prog_toggles, axis=0).astype(np.uint32, copy=False)
            xz_mat = np.stack(prog_xz, axis=0).astype(np.uint32, copy=False)
            prog_npz = out_dir / "toggles" / f"{prog}.npz"
            _write_npz_atomic(
                prog_npz,
                toggles=tog_mat,
                xz_toggles=xz_mat,
                window_indices=np.asarray(prog_win_indices, dtype=np.int32),
                start_cycles=np.asarray(prog_start_cycles, dtype=np.int64),
                signal_table_sha256=np.asarray(sig_sha or ""),
            )
            npz_rel = prog_npz.relative_to(out_dir).as_posix()
            outputs_sha[npz_rel] = manifest.file_sha256(str(prog_npz))
            labels_out["programs"][prog] = {"split": split_name, "windows": prog_labels}
            toggling_union = int(np.count_nonzero(tog_mat.sum(axis=0, dtype=np.uint64)))
            total_xz = int(xz_mat.sum(dtype=np.uint64))
            per_win_toggling = [int(np.count_nonzero(row)) for row in tog_mat]
        else:
            toggling_union = 0
            total_xz = int(sum(int(x.sum(dtype=np.uint64)) for x in prog_xz))
            per_win_toggling = [int(np.count_nonzero(row)) for row in prog_toggles]

        program_summaries[prog] = {
            "split": split_name,
            "windows_requested": len(starts),
            "windows_ok": len(prog_toggles),
            "windows_skipped_resume": n_skipped,
            "windows_failed": n_failed,
            "toggles_npz": npz_rel,
            "toggling_signals_union": toggling_union,
            "toggling_signals_per_window": per_win_toggling,
            "total_xz_changes": total_xz,
            "max_total_rel_diff": max((w["total_rel_diff"] for w in prog_labels), default=None),
            "g81b_region_share_match": g81b_share_match,
        }

    if signals_path.is_file():
        outputs_sha["signals.tsv"] = manifest.file_sha256(str(signals_path))

    labels_path = out_dir / "labels.json"
    _write_json_atomic(labels_out, labels_path)
    outputs_sha["labels.json"] = manifest.file_sha256(str(labels_path))

    ok = len(failures) == 0 and bool(selected)
    rec = {
        "gate": "G79p",
        "stage": "extract",
        "status": "ok" if ok else "failed",
        "ok": ok,
        "complete": ok,
        "splits": list(splits_arg),
        "split_fingerprint": split_fingerprint,
        "sealed_registration_sha256": sealed_sha,
        "total_rtol": float(total_rtol),
        "expected_missing_instances": expected_missing,
        "signal_count": len(signals) if signals is not None else 0,
        "signal_table_sha256": sig_sha,
        "programs": program_summaries,
        "failures": failures,
        "inputs_sha256": inputs_sha,
        "outputs_sha256": outputs_sha,
        "wall_s": time.perf_counter() - t0,
        "peak_rss_bytes": peak_rss_bytes(),
    }
    _write_json_atomic(rec, out_dir / "manifest.json")
    return (0 if ok else 1), rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True, help="Output directory")
    ap.add_argument("--splits", default="train,cal", help="Comma-separated G84 splits (default: train,cal)")
    ap.add_argument("--programs", default=None, help="Optional comma-separated program subset")
    ap.add_argument("--max-windows", type=int, default=None, help="Optional per-program window cap (smoke runs)")
    ap.add_argument("--sealed", default=None, help="Registration SHA-256 required to touch test-split programs")
    ap.add_argument("--total-rtol", type=float, default=DEFAULT_TOTAL_RTOL, help="A2 placed-sum vs Total rel tol")
    ap.add_argument("--g84-cases", type=Path, default=DEFAULT_G84_CASES)
    ap.add_argument("--g84-record", type=Path, default=DEFAULT_G84_RECORD)
    ap.add_argument("--g81b-run", type=Path, default=DEFAULT_G81B_RUN)
    ap.add_argument("--g81b-record", type=Path, default=DEFAULT_G81B_RECORD)
    ap.add_argument("--locations", type=Path, default=DEFAULT_LOCATIONS)
    ap.add_argument("--registration", type=Path, default=DEFAULT_REGISTRATION)
    args = ap.parse_args(argv)

    splits_arg = [s.strip() for s in args.splits.split(",") if s.strip()]
    programs_arg = [p.strip() for p in args.programs.split(",") if p.strip()] if args.programs else None

    rc, rec = run_extraction(
        args.out,
        splits_arg=splits_arg,
        programs_arg=programs_arg,
        max_windows=args.max_windows,
        sealed_sha=args.sealed,
        total_rtol=args.total_rtol,
        g84_cases_path=args.g84_cases,
        g84_record_path=args.g84_record,
        g81b_run_dir=args.g81b_run,
        g81b_record_path=args.g81b_record,
        locations_path=args.locations,
        registration_path=args.registration,
    )
    print(
        json.dumps(
            {
                "status": rec["status"],
                "ok": rec["ok"],
                "signal_count": rec["signal_count"],
                "expected_missing_instances": rec["expected_missing_instances"],
                "wall_s": round(rec["wall_s"], 3),
                "peak_rss_bytes": rec["peak_rss_bytes"],
                "failures": rec["failures"],
                "programs": rec["programs"],
            },
            indent=2,
        )
    )
    return rc


if __name__ == "__main__":
    sys.exit(main())
