"""F46 capture: the scale-factor rule reproduces G81b's pinned scale.txt and refuses failed dry runs."""
from pathlib import Path

import pytest

from gates.f46.capture.scale import scale_factors

G81B = Path(__file__).resolve().parents[1] / "gates" / "g81b"


def test_scale_factors_reproduce_g81b_pinned_scale_file():
    got = scale_factors((G81B / "dry" / "dry_run2.log").read_text().splitlines())
    lines = (G81B / "scale.txt").read_text().splitlines()
    pinned = {a: int(b) for a, b in (line.split() for line in lines if line.strip())}
    assert got == pinned


def test_capture_check_passes_g109_crc32_and_flags_a_failed_verify(tmp_path):
    from gates.f46.capture.check import check_program
    assert check_program(G81B / "runs" / "g109-ibex-tt", "crc32") == []
    (tmp_path / "windows").mkdir()
    (tmp_path / "windows" / "st.txt").write_text("2000\n")
    (tmp_path / "st").mkdir()
    (tmp_path / "st" / "run.log").write_text("RESULT result=00000001 done=1 done_cycle=9 start=100 stop=2500 cycles=9\n")
    fails = check_program(tmp_path, "st")
    assert any("result=00000001" in f for f in fails) and any("w000.vcd missing" in f for f in fails)


def test_scale_factors_refuse_a_failed_verify():
    with pytest.raises(ValueError):
        scale_factors(["cubic wall_s=9 RESULT result=00000001 done=1 done_cycle=10 start=1 stop=9 cycles=10"])
