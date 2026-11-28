"""Unit tests for G79p VCD toggle extraction and OpenSTA label checks."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.g79p import extract
from opentsense.power import vcdtoggle


def _synthetic_vcd(
    *,
    extra_dut_var: str = "",
    use_dumpvars: bool = True,
    body_lines: list[str] | None = None,
) -> str:
    header = [
        "$version Synthetic VCD $end",
        "$timescale 1ps $end",
        " $scope module $rootio $end",
        "  $var wire 32 r0 cyc_o [31:0] $end",
        " $upscope $end",
        " $scope module tb $end",
        "  $var wire 1 ! clk $end",
        "  $var wire 32 t0 cyc [31:0] $end",
        "  $var wire 32 t1 start_cyc [31:0] $end",
        "  $var wire 32 t2 stop_cyc [31:0] $end",
        "  $var wire 16 t3 rg0 [15:0] $end",
        "  $var wire 16 t4 rp0 [15:0] $end",
        "  $var wire 32 t5 tg0 [31:0] $end",
        "  $var wire 1 t6 marker_only $end",
        "  $scope module dut $end",
        "   $var wire 1 ! clk_i $end",
        "   $var wire 1 \" net_a $end",
        "   $var wire 32 b0 bus_w [31:0] $end",
        "   $scope module u0 $end",
        "    $var wire 1 \" net_a_alias $end",
        "    $var wire 1 # net_b $end",
    ]
    if extra_dut_var:
        header.append(f"    {extra_dut_var}")
    header.extend(
        [
            "   $upscope $end",
            "  $upscope $end",
            " $upscope $end",
            "$enddefinitions $end",
        ]
    )
    if body_lines is None:
        if use_dumpvars:
            body_lines = [
                "#0",
                "$dumpvars",
                "0!",
                '0"',
                "x#",
                "0t6",
                "b0000000000000000 t3",
                "$end",
                "#10",
                "1!",
                '1"',
                "1#",
                "1t6",
                "b0000000000000001 t3",
                "#20",
                "0!",
                '1"',  # redundant same-value emission must not increment
                "x#",
                "#30",
                "1!",
                "z#",
            ]
        else:
            # Verilator-style: no $dumpvars, initial dump at first non-zero timestamp
            body_lines = [
                "#20699550",
                "0!",
                '0"',
                "1#",
                "0t6",
                "b0000000000000000 t3",
                "#20700000",
                "1!",
                '1"',
                "0#",
                "#20700450",
                "0!",
                "x#",
            ]
    return "\n".join(header + body_lines) + "\n"


def _synthetic_opensta_report(
    inst_powers: list[tuple[str, float]],
    *,
    total_override: float | None = None,
    unannotated: int = 0,
) -> str:
    total = sum(p for _, p in inst_powers) if total_override is None else total_override
    lines = [
        f"Annotated {100 - unannotated} pin activities.",
        f"vcd         {100 - unannotated}",
        f"unannotated {unannotated}",
        "Group Internal Switching Leakage Total",
        "--------------------------------------------------------------------------------",
        f"Total {total * 0.6:.10e} {total * 0.39:.10e} {total * 0.01:.10e} {total:.10e} 100.0%",
        "Internal Switching Leakage Total",
        "------------------------------------------------------------",
    ]
    for name, p in inst_powers:
        lines.append(f" {p * 0.6:.10e} {p * 0.39:.10e} {p * 0.01:.10e} {p:.10e} {name}")
    return "\n".join(lines) + "\n"


def _make_mini_env(tmp_path: Path):
    loc = tmp_path / "ibex_loc.csv"
    loc.write_text(
        "box,0,0,40,40\n"
        "c00,5,5\n"   # tile (0, 0) -> quad 0
        "c03,35,5\n"  # tile (0, 3) -> quad 1
        "c30,5,35\n"  # tile (3, 0) -> quad 2
        "c33,35,35\n",  # tile (3, 3) -> quad 3
        encoding="utf-8",
    )
    fp = "a" * 64
    cases = tmp_path / "cases.json"
    cases.write_text(
        json.dumps(
            {
                "sha256": fp,
                "programs_by_split": {
                    "train": ["prog_a"],
                    "cal": ["prog_b"],
                    "test": ["matmult-int"],
                },
            }
        ),
        encoding="utf-8",
    )
    g84_rec = tmp_path / "g84_result.json"
    g84_rec.write_text(json.dumps({"case_set": {"sha256": fp}}), encoding="utf-8")

    g81b = tmp_path / "g81b"
    (g81b / "windows").mkdir(parents=True)
    for prog, starts in [("prog_a", [1000, 2000]), ("prog_b", [3000]), ("matmult-int", [4000])]:
        (g81b / "windows" / f"{prog}.txt").write_text("\n".join(map(str, starts)) + "\n", encoding="utf-8")
        (g81b / prog / "power").mkdir(parents=True)
        for i in range(len(starts)):
            (g81b / prog / f"w{i:03d}.vcd").write_text(_synthetic_vcd(use_dumpvars=(i == 0)), encoding="utf-8")
            (g81b / prog / "power" / f"w{i:03d}.txt").write_text(
                _synthetic_opensta_report(
                    [("c00", 1e-3), ("c03", 2e-3), ("c30", 3e-3), ("c33", 4e-3), ("hier_unplaced", 5e-4)],
                    total_override=10e-3,
                ),
                encoding="utf-8",
            )
    return {
        "g84_cases_path": cases,
        "g84_record_path": g84_rec,
        "g81b_run_dir": g81b,
        "g81b_record_path": None,
        "locations_path": loc,
        "registration_path": tmp_path / "registration.md",
    }


def test_parse_header_excludes_tb_and_multibit_and_deduplicates_aliases(tmp_path):
    vcd = tmp_path / "w000.vcd"
    vcd.write_text(_synthetic_vcd(), encoding="utf-8")
    sigs = vcdtoggle.parse_vcd_header(vcd)
    assert [(s.id_code, s.name, s.alias_count) for s in sigs] == [
        ("!", "tb.dut.clk_i", 1),
        ('"', "tb.dut.net_a", 2),
        ("#", "tb.dut.u0.net_b", 1),
    ]


def test_count_toggles_excludes_initial_dump_and_separates_xz(tmp_path):
    # Case 1: IEEE-1364 #0 + $dumpvars ... $end
    vcd1 = tmp_path / "dumpvars.vcd"
    vcd1.write_text(_synthetic_vcd(use_dumpvars=True), encoding="utf-8")
    sigs = vcdtoggle.parse_vcd_header(vcd1)
    counts, xz = vcdtoggle.count_toggles(vcd1, sigs)
    # !: 0 -> 1 -> 0 -> 1 (3 changes)
    # ": 0 -> 1 -> 1 (1 change, redundant same-value ignored)
    # #: x(dump) -> 1 (1 0/1 change) -> x (1 xz) -> z (1 xz)
    assert counts.dtype == np.uint32 and xz.dtype == np.uint32
    assert counts.tolist() == [3, 1, 1]
    assert xz.tolist() == [0, 0, 2]

    # Case 2: Verilator style (no $dumpvars, first timestamp #20699550 is initial dump)
    vcd2 = tmp_path / "verilator.vcd"
    vcd2.write_text(_synthetic_vcd(use_dumpvars=False), encoding="utf-8")
    counts2, xz2 = vcdtoggle.count_toggles(vcd2, sigs)
    assert counts2.tolist() == [2, 1, 1]
    assert xz2.tolist() == [0, 0, 1]


def test_count_toggles_rejects_malformed_lines_and_nonmonotonic_ts(tmp_path):
    sigs = [vcdtoggle.SignalEntry("!", "tb.dut.clk_i", 1)]
    bad_cases = [
        ["#0", "0!", "#10", "GARBAGE_LINE"],
        ["#0", "0!", "#20", "1!", "#10", "0!"],
        ["#0", "0!", "#10", "1 bad id"],
        ["#0", "0!", "#10", "b1010"],
    ]
    for idx, body in enumerate(bad_cases):
        p = tmp_path / f"bad_{idx}.vcd"
        p.write_text(_synthetic_vcd(body_lines=body), encoding="utf-8")
        with pytest.raises(ValueError):
            vcdtoggle.count_toggles(p, sigs)


def test_extract_refuses_header_mismatch_and_records_failure(tmp_path):
    env = _make_mini_env(tmp_path)
    # Alter w001 header to add an extra 1-bit signal under tb.dut
    (env["g81b_run_dir"] / "prog_a" / "w001.vcd").write_text(
        _synthetic_vcd(extra_dut_var="$var wire 1 $ extra_net $end"),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    rc, rec = extract.run_extraction(out, splits_arg=["train"], **env)
    assert rc == 1
    assert rec["ok"] is False
    assert rec["programs"]["prog_a"]["windows_ok"] == 1
    assert rec["programs"]["prog_a"]["windows_failed"] == 1
    assert rec["programs"]["prog_a"]["toggles_npz"] is None
    assert any("header differs" in f["error"] for f in rec["failures"])


def test_extract_refuses_test_split_unless_sealed_matches_registration(tmp_path):
    env = _make_mini_env(tmp_path)
    # Plant unreadable / corrupted content in test VCD to prove it is never opened without valid seal
    (env["g81b_run_dir"] / "matmult-int" / "w000.vcd").write_text("CORRUPT_SHOULD_NOT_OPEN", encoding="utf-8")

    with pytest.raises(PermissionError):
        extract.run_extraction(tmp_path / "out1", splits_arg=["test"], **env)

    with pytest.raises(PermissionError):
        extract.run_extraction(tmp_path / "out2", splits_arg=["train"], programs_arg=["matmult-int"], **env)

    # Wrong sealed hash / missing registration file must also refuse
    with pytest.raises(PermissionError):
        extract.run_extraction(tmp_path / "out3", splits_arg=["test"], sealed_sha="b" * 64, **env)

    # Now create valid registration + restore test VCD and verify matching seal unlocks it
    reg = env["registration_path"]
    reg.write_text("# G79p registration\n", encoding="utf-8")
    reg_sha = hashlib.sha256(reg.read_bytes()).hexdigest()
    (env["g81b_run_dir"] / "matmult-int" / "w000.vcd").write_text(_synthetic_vcd(), encoding="utf-8")

    rc, rec = extract.run_extraction(tmp_path / "out4", splits_arg=["test"], sealed_sha=reg_sha, **env)
    assert rc == 0
    assert rec["ok"] is True
    assert rec["sealed_registration_sha256"] == reg_sha


def test_extract_fails_on_label_total_mismatch_and_missing_count_change(tmp_path):
    env = _make_mini_env(tmp_path)
    # Plant 1% mismatch between placed sum (10 mW) and Total line (10.1 mW)
    (env["g81b_run_dir"] / "prog_a" / "power" / "w001.txt").write_text(
        _synthetic_opensta_report(
            [("c00", 1e-3), ("c03", 2e-3), ("c30", 3e-3), ("c33", 4e-3), ("hier_unplaced", 5e-4)],
            total_override=10.1e-3,
        ),
        encoding="utf-8",
    )
    rc, rec = extract.run_extraction(tmp_path / "out_tot", splits_arg=["train"], **env)
    assert rc == 1
    assert any("differs from Total" in f["error"] for f in rec["failures"])

    # Restore exact total but change missing-instance count on w001 (0 missing vs 1 missing on w000)
    (env["g81b_run_dir"] / "prog_a" / "power" / "w001.txt").write_text(
        _synthetic_opensta_report(
            [("c00", 1e-3), ("c03", 2e-3), ("c30", 3e-3), ("c33", 4e-3)],
            total_override=10e-3,
        ),
        encoding="utf-8",
    )
    rc2, rec2 = extract.run_extraction(tmp_path / "out_miss", splits_arg=["train"], **env)
    assert rc2 == 1
    assert any("missing_instances" in f["error"] for f in rec2["failures"])


def test_extract_end_to_end_labels_and_per_window_resume(tmp_path):
    env = _make_mini_env(tmp_path)
    # Break w001 on first run; w000 must succeed and cache, w001 must fail and keep exit=1
    bad_vcd = env["g81b_run_dir"] / "prog_a" / "w001.vcd"
    good_vcd_text = bad_vcd.read_text(encoding="utf-8")
    bad_vcd.write_text(_synthetic_vcd(body_lines=["#0", "0!", "#10", "BAD_LINE"]), encoding="utf-8")

    out = tmp_path / "out"
    rc1, rec1 = extract.run_extraction(out, splits_arg=["train", "cal"], **env)
    assert rc1 == 1
    assert rec1["programs"]["prog_a"]["windows_ok"] == 1
    assert rec1["programs"]["prog_a"]["windows_failed"] == 1
    assert rec1["programs"]["prog_b"]["windows_ok"] == 1

    # Repair w001 and resume: prog_a/w000 and prog_b/w000 must be skipped via resume
    bad_vcd.write_text(good_vcd_text, encoding="utf-8")
    rc2, rec2 = extract.run_extraction(out, splits_arg=["train", "cal"], **env)
    assert rc2 == 0
    assert rec2["ok"] is True
    assert rec2["programs"]["prog_a"]["windows_skipped_resume"] == 1
    assert rec2["programs"]["prog_b"]["windows_skipped_resume"] == 1

    # Check outputs: signals.tsv, toggles/prog_a.npz, labels.json, manifest.json
    with np.load(out / "toggles" / "prog_a.npz", allow_pickle=False) as arr:
        assert arr["toggles"].dtype == np.uint32
        assert arr["toggles"].shape == (2, 3)
        assert arr["toggles"][0].tolist() == [3, 1, 1]
        assert arr["toggles"][1].tolist() == [2, 1, 1]
        assert arr["window_indices"].tolist() == [0, 1]
        assert arr["start_cycles"].tolist() == [1000, 2000]

    labels = json.loads((out / "labels.json").read_text(encoding="utf-8"))
    w0 = labels["programs"]["prog_a"]["windows"][0]
    assert np.isclose(w0["total_W"], 10e-3)
    assert np.allclose(w0["quadrants_2x2_W"], [[1e-3, 2e-3], [3e-3, 4e-3]])
    assert w0["missing_instances"] == 1
    assert "signals.tsv" in rec2["outputs_sha256"]
    assert "labels.json" in rec2["outputs_sha256"]
    assert "toggles/prog_a.npz" in rec2["outputs_sha256"]


def test_extract_refuses_split_fingerprint_mismatch(tmp_path):
    env = _make_mini_env(tmp_path)
    env["g84_record_path"].write_text(json.dumps({"case_set": {"sha256": "f" * 64}}), encoding="utf-8")
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        extract.run_extraction(tmp_path / "out_bad_fp", splits_arg=["train"], **env)

