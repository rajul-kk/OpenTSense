"""F74's sealed scorer (gates/f74/evaluate.py) on open development data only: G109's g71 test rows, leakage tier, read by the fresh
chip; no fresh file is loaded."""
import json

import numpy as np
import pytest

from gates.f74 import evaluate as ev
from gates.f74 import leak
from gates.f74.dry import devref
from opentsense.bench.cases import CaseSet


@pytest.fixture(scope="module")
def dev_set():
    base = CaseSet.load(devref.BASE)
    return devref.read_dev(leak.apply(ev.build.with_train(devref.test_only(base), base)), "ideal_gauss", 1)


def test_group_medians_and_reference(dev_set):
    med, g = ev.group_medians(dev_set, ["average", "ridge_upre"])
    assert set(med["ridge_upre"]["peak_err_K"]) == {str(q) for q in np.unique(g)} and len(g) == 80
    assert "mlp_3seed" not in med
    ref = ev.load(f"{ev.DRY}/devref.json")["sets"]
    want = ref["g71_test_ideal_gauss"]["estimators"]["ridge_upre"]["peak_err_K"]
    assert med["ridge_upre"]["peak_err_K"] == pytest.approx(want)       # same fit, same chip: reproduces devref
    assert len(ev.reference(ref, "unseen-workload", "ideal_gauss", "mlp_3seed", "peak_err_K")) == 9
    assert len(ev.reference(ref, "unseen-hotspot", "ideal_gauss", "ridge_upre", "pow_rel")) == 8


@pytest.mark.parametrize("bad", [slice(0, 1), slice(None)])
def test_non_finite_errors_are_invalid(dev_set, monkeypatch, bad):
    n = len(dev_set.idx("test"))
    v = np.ones((n, dev_set.T.shape[1]))
    v[bad] = np.nan
    monkeypatch.setattr(ev, "score", lambda *a, **k: (None, {"average": {"peak_err_K": v, "pow_rel": v * 0 + 1}}))
    with pytest.raises(SystemExit, match="INVALID"):
        ev.group_medians(dev_set, ["average"])


def test_coverage_is_a_fraction_with_its_level(dev_set):
    die = int(np.flatnonzero(dev_set.buried)[0])
    c = ev.coverage(dev_set, die, np.float64(0.78))
    assert 0 <= c["ctrl_median"] <= c["dwr_pool"] <= 1 and c["level"] == 0.78
    assert c["control_holds"] and c["pass"] == (c["dwr_pool"] >= 0.78)
    low = ev.coverage(dev_set, die, 0.0)                      # control at or above the level: INCONCLUSIVE
    assert not low["control_holds"] and low["pass"] is None
    json.dumps(c)


def test_floor_sd_for_mlp_3seed():
    floors = ev.load(f"{ev.DRY}/floor_b.json")["files"]
    sd = ev.floor_sd(floors, "fresh-workload_ideal_gauss.npz", "mlp_3seed", "peak_err_K")
    assert np.isfinite(sd) and sd >= 0


def test_main_end_to_end_on_a_development_file(dev_set, tmp_path, monkeypatch):
    dev_set.save(tmp_path / "fresh-workload_ideal_gauss.npz")
    (tmp_path / "build_leak.json").write_text(json.dumps({"case_sets_sha256": {"fresh-workload_ideal_gauss.npz": ""}}))
    monkeypatch.setattr(ev, "CASES", str(tmp_path))
    monkeypatch.setattr(ev, "TAGS", {"fresh-workload": "unseen-workload"})
    monkeypatch.setattr(ev.build, "PROFILES", ("ideal_gauss",))
    monkeypatch.setattr(ev, "check_case", lambda *a: None)    # the stand-in has no build hash
    ev.main(tmp_path / "out")
    res = json.loads((tmp_path / "out" / "result.json").read_text())
    verdict = {k.split("|")[1] for k in res["verdicts"]}
    assert len(verdict) == 18 and "mlp_3seed" in verdict and not verdict & ev.NO_VERDICT
    assert set(res["group_medians"]["fresh-workload_ideal_gauss.npz"]) == {*ev.REGISTRY, "mlp_3seed"}
    assert {c["metric"] for c in res["non_inferiority"] if c["estimator"] == "field_model"} == {"peak_err_K"}
    assert res["coverage"]["fresh-workload_ideal_gauss.npz"]["control_holds"]
