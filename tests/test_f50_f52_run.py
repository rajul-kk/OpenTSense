import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPLIT = json.loads((ROOT / "gates/g84/dry/cases.json").read_text(encoding="utf-8"))["programs_by_split"]
TT_RESULT = ROOT / "gates/g81b/runs/g109-ibex-tt/result.json"
needs_tt = pytest.mark.skipif(not TT_RESULT.exists(), reason="G109's TT run is not on this machine")


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@needs_tt
def test_f52_result_copy_scales_test_programs_only(tmp_path):
    f52 = _load("f52_run", "gates/f52/run.py")
    base = json.loads(TT_RESULT.read_text(encoding="utf-8"))["programs"]
    new = json.loads(f52.result_copy(2.0, tmp_path / "r.json").read_text(encoding="utf-8"))["programs"]
    for p in base:
        want = base[p]["dyn_W"]["mean"] * (2.0 if p in SPLIT["test"] else 1.0) if "dyn_W" in base[p] else None
        assert (new[p]["dyn_W"]["mean"] if want is not None else None) == want


@needs_tt
def test_f50_budget_scale_is_the_train_median_level():
    f50 = _load("f50_run", "gates/f50/run.py")
    split = f50.split_of()
    assert f50.budget_scale({p: 0.5 for p in split}, split) == pytest.approx(0.5)
    assert f50.budget_scale({p: 1.0 for p in split}, split) == pytest.approx(1.0)


@needs_tt
def test_f50_bar_needs_a_finite_contrast_within_the_margin():
    f50 = _load("f50_run", "gates/f50/run.py")
    con = {"g71/tree/ridge_map/peak_err_K": {"diff": 0.03}, "g71/tree/field_model/peak_err_K": {"diff": 0.031},
           "s2/tree/ridge_map/peak_err_K": {"diff": None, "non_finite": True}}
    bar = f50.bar_checks(con)
    assert bar == {"g71/ridge_map": True, "g71/field_model": False, "s2/ridge_map": False, "s2/field_model": False}


@needs_tt
def test_f52_bar_compares_each_corner_with_tt():
    f52 = _load("f52_run", "gates/f52/run.py")

    def meta(err):
        cell = {"all": {"peak_err_K": {"mean_group_median": err}, "pow_rel": None}}
        return {"estimators": {n: {"summary": {d: cell for d in ("bot", "base")}} for n in f52.NAMES}}

    units = {f"{s}_{v}": meta(e) for s in f52.STACKS
             for v, e in {"TT": 0.2, "FF": 0.3, "SS": 0.31, "SS_slow": float("nan")}.items()}
    _, bar = f52.table_and_bar(units)
    assert bar["g71/ridge_map/FF"] and not bar["g71/ridge_map/SS"] and not bar["s2/field_model/SS_slow"]


def test_gating_refuses_test_programs_without_gated_flag(monkeypatch, tmp_path):
    gating = _load("f50_gating", "gates/f50/dry/gating.py")
    monkeypatch.setattr(sys, "argv", ["gating.py", str(tmp_path / "o.jsonl"), SPLIT["test"][0]])
    with pytest.raises(SystemExit, match="refusing"):
        gating.main()
