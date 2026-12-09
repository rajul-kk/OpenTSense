"""F51 run.py guards: pins, the attempt marker, records on any stop, timeline alignment.

Usage (opentsense/): python -m pytest gates/f51/dry/test_guards.py -q   (no case is built; nothing is scored)
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f51 import run  # noqa: E402


@pytest.fixture
def out():
    d = ROOT / "gates/f51/dry/_guard_test"
    shutil.rmtree(d, ignore_errors=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def test_partial_pins_refused(tmp_path, monkeypatch):
    p = tmp_path / "pins.json"
    p.write_text(json.dumps({"inputs": {}, "image_id": "x"}))
    monkeypatch.setattr(run, "PINS", p)
    with pytest.raises(run.Invalid, match="lacks required entries"):
        run.load_pins(run.manifest.file_sha256(str(p)))


def test_unregistered_pins_refused(tmp_path, monkeypatch):
    p = tmp_path / "pins.json"
    p.write_text(json.dumps({"inputs": {}, "image_id": "x"}))
    monkeypatch.setattr(run, "PINS", p)
    with pytest.raises(run.Invalid, match="not the registered"):
        run.load_pins("0" * 64)


def test_gated_needs_registered_digest():
    with pytest.raises(SystemExit, match="registered pins.json sha256"):
        run.main("gated", str(run.MODES["gated"]["out"]))


def test_code_sha_survives_missing_module(tmp_path, monkeypatch):
    gone = run.ROOT / "gates/f51/dry/_gone_module.py"
    fake = type(sys)("_gone_module")
    fake.__file__ = str(gone)
    monkeypatch.setitem(sys.modules, "_gone_module", fake)
    assert run.code_sha()["gates/f51/dry/_gone_module.py"] == "missing"


def test_stop_while_hashing_code_writes_fail_record(out, monkeypatch):
    def invalid(*a, **k):
        raise run.Invalid("bad input")

    def interrupted():
        raise KeyboardInterrupt
    monkeypatch.setattr(run.banks, "compute", invalid)
    monkeypatch.setattr(run, "code_sha", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run.main("dry", str(out))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["verdict"] == "FAIL" and "KeyboardInterrupt" in res["failed_control"]


def test_error_while_hashing_code_is_fail(out, monkeypatch):
    def invalid(*a, **k):
        raise run.Invalid("bad input")

    def denied():
        raise PermissionError("locked")
    monkeypatch.setattr(run.banks, "compute", invalid)
    monkeypatch.setattr(run, "code_sha", denied)
    run.main("dry", str(out))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["verdict"] == "FAIL" and "PermissionError" in res["failed_control"]
    assert "PermissionError" in res["code_sha256"]["error"]


def test_invalid_writes_inconclusive_record(out, monkeypatch):
    def invalid(*a, **k):
        raise run.Invalid("bad input")
    monkeypatch.setattr(run.banks, "compute", invalid)
    run.main("dry", str(out))       # returns: no stray exception after the record
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["verdict"] == "INCONCLUSIVE" and res["invalid"] == "bad input"


def test_pin_mismatches_lists_missing_changed_and_image(monkeypatch):
    monkeypatch.setattr(run, "image_id", lambda: "other")
    rel = "gates/f51/dry/test_guards.py"
    pins = {"inputs": {rel: "0" * 64, "gates/f51/no_such_file": "0" * 64}, "image_id": "pinned"}
    assert run.pin_mismatches(pins) == [rel, "gates/f51/no_such_file", run.IMAGE]


def test_timeline_misaligned(tmp_path):
    t = tmp_path / "timeline.csv"
    np.savetxt(t, [[1000, 1], [2500, 1], [-2601, 1]], delimiter=",", fmt="%d")
    with pytest.raises(run.Invalid):
        run.timeline_rows(t, 2600)
    np.savetxt(t, [[1000, 1], [2000, 1], [-2601, 1]], delimiter=",", fmt="%d")
    assert run.timeline_rows(t, 2600) == 3


@pytest.mark.parametrize("exc", [RuntimeError("boom"), KeyboardInterrupt(), SystemExit("helper exit")])
def test_any_stop_writes_fail_record_and_marker_blocks_retry(out, monkeypatch, exc):
    def stop(*a, **k):
        raise exc
    monkeypatch.setattr(run.banks, "compute", stop)
    if isinstance(exc, Exception):
        run.main("dry", str(out))
    else:
        with pytest.raises(type(exc)):
            run.main("dry", str(out))
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert res["verdict"] == "FAIL" and type(exc).__name__ in res["failed_control"]
    assert (out / "started").exists()
    with pytest.raises(SystemExit):
        run.main("dry", str(out))       # not empty: refused, the record stays
    assert json.loads((out / "result.json").read_text(encoding="utf-8")) == res


def test_marker_alone_blocks(out):
    out.mkdir(parents=True)
    (out / "started").touch()
    with pytest.raises(SystemExit):
        run.main("dry", str(out))
    assert not (out / "result.json").exists()
