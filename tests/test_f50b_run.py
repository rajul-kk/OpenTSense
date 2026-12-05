"""F50b's sealed scorer (gates/f50/real/run.py): each bar conjunct and each control can fail on its own."""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("f50b_run", ROOT / "gates/f50/real/run.py")
run_b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_b)

CONJUNCTS = [f"{s}/{n}" for s in ("g71", "s2") for n in ("ridge_map", "field_model")]


def contrasts_with(diffs):
    return {f"{k.split('/')[0]}/real/{k.split('/')[1]}/peak_err_K": {"diff": d} for k, d in diffs.items()}


def test_bar_passes_at_the_threshold():
    bar = run_b.bar_checks(contrasts_with({k: 0.03 for k in CONJUNCTS}))
    assert bar == {k: True for k in CONJUNCTS}


@pytest.mark.parametrize("failing", CONJUNCTS)
def test_each_bar_conjunct_fails_alone(failing):
    bar = run_b.bar_checks(contrasts_with({k: (0.031 if k == failing else -0.05) for k in CONJUNCTS}))
    assert [k for k, v in bar.items() if not v] == [failing]


@pytest.mark.parametrize("bad", [None, float("nan"), "missing"])
def test_missing_or_non_finite_contrast_fails(bad):
    diffs = {k: -0.05 for k in CONJUNCTS}
    con = contrasts_with(diffs)
    if bad == "missing":
        del con["g71/real/ridge_map/peak_err_K"]
    else:
        con["g71/real/ridge_map/peak_err_K"] = {"diff": bad, "non_finite": True}
    assert run_b.bar_checks(con)["g71/ridge_map"] is False


def test_contrast_flags_non_finite():
    unit = {"per": {"ridge_map": {"peak_err_K": np.array([[0.1], [np.nan]])}}, "dies": ["bot"],
            "groups": np.array(["a", "b"])}
    base = {"per": {"ridge_map": {"peak_err_K": np.array([[0.1], [0.2]])}}, "dies": ["bot"],
            "groups": np.array(["a", "b"])}
    assert run_b.contrast(unit, base, "bot", "ridge_map", "peak_err_K") == {"diff": None, "non_finite": True}
    assert run_b.contrast(unit, base, "bot", "ridge_map", "rmse_K") is None


def test_pinned_check_refuses_a_changed_input(monkeypatch):
    run_b.check_pinned()
    monkeypatch.setitem(run_b.PINNED, run_b.LEVELS, "0" * 64)
    with pytest.raises(SystemExit, match="differ from the registration"):
        run_b.check_pinned()


def test_part_a_ratio_control():
    rows = run_b.load_rows(run_b.GATING_TEST)
    rec = json.loads((ROOT / run_b.PART_A_RECORD).read_text(encoding="utf-8"))["ratios"]
    run_b.check_part_a_ratios(rows, rec)
    rec = {a: dict(v) for a, v in rec.items()}
    rec["tree"]["md5sum"] += 1e-9
    with pytest.raises(SystemExit, match="tree ratio of md5sum"):
        run_b.check_part_a_ratios(rows, rec)


def test_budget_control():
    run_b.check_budget(run_b.BUDGET_K)
    with pytest.raises(SystemExit, match="budget scale"):
        run_b.check_budget(run_b.BUDGET_K + 1e-9)


RESULT = "RESULT result=00000000 done=1 done_cycle=900 start=10 stop=900 cycles=901"
WINDOWS = "WINDOWS written=2 requested=2 truncated=0"


@pytest.fixture
def capture(tmp_path, monkeypatch):
    """A one-program sealed capture (2 windows) laid out as capture.sh writes it, with traincal's inputs."""
    g, runs = tmp_path / "g109", tmp_path / "runs"
    (g / "windows").mkdir(parents=True)
    (g / "windows" / "p.txt").write_text("100\n200\n")
    (g / "p").mkdir()
    (g / "p" / "run.log").write_text(RESULT + "\n")
    layout = [run_b.levels.LOC, run_b.levels.LOC.parents[1] / "sim/ibex/netlist.v"]
    inputs = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in layout)
    for rid in ("traincal", "test"):
        (runs / rid).mkdir(parents=True)
        (runs / rid / "inputs.sha256").write_text(inputs)
    run = runs / "test"
    (run / "p" / "power").mkdir(parents=True)
    (run / "p" / "done").touch()
    (run / "p" / "run.log").write_text("noise\n" + RESULT + "\n" + WINDOWS + "\n")
    for w in ("w000", "w001"):
        (run / "p" / "power" / f"{w}.txt").write_text("report")
    monkeypatch.setattr(run_b, "G", g)
    monkeypatch.setattr(run_b, "RUNS", runs)
    monkeypatch.setattr(run_b, "TEST", ("p",))
    monkeypatch.setattr(run_b.check_power, "problem", lambda loc, f, ann: None)
    return run, [{"program": "p", "window": "w000"}, {"program": "p", "window": "w001"}]


def test_capture_control_passes(capture):
    run_b.check_capture(*capture)


def test_capture_control_refuses_other_inputs(capture):
    run, rows = capture
    (run / "inputs.sha256").write_text("def  x\n")
    with pytest.raises(SystemExit, match="inputs differ"):
        run_b.check_capture(run, rows)


def test_capture_control_refuses_another_result(capture):
    run, rows = capture
    (run / "p" / "run.log").write_text(RESULT.replace("cycles=901", "cycles=902") + "\n" + WINDOWS + "\n")
    with pytest.raises(SystemExit, match="RESULT"):
        run_b.check_capture(run, rows)


def test_capture_control_refuses_unfinished_sim(capture):
    run, rows = capture
    (run / "p" / "done").unlink()
    with pytest.raises(SystemExit, match="did not finish"):
        run_b.check_capture(run, rows)


@pytest.mark.parametrize("change", ["extra_power", "missing_power", "duplicate_row"])
def test_capture_control_refuses_misaligned_keys(capture, change):
    run, rows = capture
    if change == "extra_power":
        (run / "p" / "power" / "w002.txt").write_text("report")
    elif change == "missing_power":
        (run / "p" / "power" / "w001.txt").unlink()
    else:
        rows = rows + [rows[0]]
    with pytest.raises(SystemExit, match="one for one"):
        run_b.check_capture(run, rows)


def test_capture_control_refuses_incomplete_report(capture, monkeypatch):
    monkeypatch.setattr(run_b.check_power, "problem", lambda loc, f, ann: "no Total line" if "w001" in str(f) else None)
    with pytest.raises(SystemExit, match="p/w001: no Total line"):
        run_b.check_capture(*capture)


def test_capture_control_refuses_truncated_windows(capture):
    run, rows = capture
    (run / "p" / "run.log").write_text(RESULT + "\n" + WINDOWS.replace("truncated=0", "truncated=1") + "\n")
    with pytest.raises(SystemExit, match="not every window"):
        run_b.check_capture(run, rows)


def test_capture_control_refuses_another_layout(capture, monkeypatch, tmp_path):
    other = tmp_path / "power" / "ibex_loc.csv"
    other.parent.mkdir()
    other.write_text("changed")
    monkeypatch.setattr(run_b.levels, "LOC", other)
    with pytest.raises(SystemExit, match="differs from the one hashed"):
        run_b.check_capture(*capture)


def test_contrast_flags_a_missing_group(monkeypatch):
    monkeypatch.setattr(run_b, "TEST", ("a", "b"))
    full = {"per": {"ridge_map": {"peak_err_K": np.array([[0.1], [0.2]])}}, "dies": ["bot"],
            "groups": np.array(["a", "b"])}
    assert run_b.contrast(full, full, "bot", "ridge_map", "peak_err_K")["diff"] == 0.0
    short = {"per": {"ridge_map": {"peak_err_K": np.array([[0.1], [0.2]])}}, "dies": ["bot"],
             "groups": np.array(["a", "a"])}
    c = run_b.contrast(short, full, "bot", "ridge_map", "peak_err_K")
    assert c["diff"] is None and "groups_mismatch" in c
    assert run_b.bar_checks({"g71/real/ridge_map/peak_err_K": c})["g71/ridge_map"] is False


def test_refusal_after_test_data_is_recorded_as_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(run_b, "check_capture", lambda r, rows: run_b.sys.exit("capture incomplete"))
    with pytest.raises(SystemExit):
        run_b.main("test", tmp_path / "out", tmp_path / "rec")
    rec = json.loads((tmp_path / "rec" / "result.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "FAIL" and rec["failed_control"] == "capture incomplete"


def test_refusal_before_test_data_is_recorded_as_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(run_b, "BUDGET_K", 0.5)
    with pytest.raises(SystemExit):
        run_b.main("test", tmp_path / "out", tmp_path / "rec")
    rec = json.loads((tmp_path / "rec" / "result.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "FAIL" and rec["failed_control"].startswith("budget scale")


def test_missing_artifact_is_recorded_as_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(run_b, "RUNS", tmp_path / "no-runs")
    with pytest.raises(FileNotFoundError):
        run_b.main("test", tmp_path / "out", tmp_path / "rec")
    rec = json.loads((tmp_path / "rec" / "result.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "FAIL" and rec["failed_control"].startswith("FileNotFoundError")


def test_refuses_cached_outputs(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "g71_real.npz").write_text("stale")
    with pytest.raises(SystemExit, match="not empty"):
        run_b.main("test", tmp_path / "out", tmp_path / "rec")
    assert not (tmp_path / "rec").exists()
