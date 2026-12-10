"""F68's runner (gates/f68/run.py): each verdict branch and each validity check, on fixtures."""
import numpy as np
import pytest

from gates.f68 import run as f68


def test_verdict_branches():
    assert f68.verdict({"precondition": False, "pass": True}) == "INCONCLUSIVE"
    assert f68.verdict({"precondition": True, "pass": True}) == "PASS"
    assert f68.verdict({"precondition": True, "pass": False}) == "FAIL"


def test_require_raises_invalid():
    f68.require(True, "unused")
    with pytest.raises(f68.Invalid, match="why"):
        f68.require(False, "why")


def fixture(random=0.5, certs=None):
    """An evaluate() result with distinct in-bounds layouts and certainty falling with k."""
    certs = certs or {k: 1.0 / k for k in f68.l2.KS}
    rows = [{"k": 8, "layout": -1, "sites": [], "peak_err_K": 0.1, "cert_K": 0.5, "peak_err_prog_K": {}},
            {"k": 0, "layout": -1, "sites": [], "peak_err_K": 0.2, "cert_K": 2.0, "peak_err_prog_K": {}}]
    for k in f68.l2.KS:
        rows += [{"k": k, "layout": j, "sites": [[j // 22, j % 22]] * 1 + [[21, x] for x in range(k - 1)],
                  "peak_err_K": 0.1, "cert_K": certs[k]} for j in range(f68.l2.N_LAYOUTS)]
    return {"rows": rows, "pooled": {"random": random}, "reference": {"g109_8": 0.1}}


def repeated_site():
    res = fixture()
    res["rows"][-1]["sites"] = [[0, 0]] * 8
    return res


def extra_row():
    res = fixture()
    res["rows"].append(dict(res["rows"][-1]))
    return res


def long_layout():
    res = fixture()
    res["rows"][-1]["sites"] = res["rows"][-1]["sites"] + [[0, 0]]
    return res


def nan_pooled():
    res = fixture()
    res["pooled"]["cert_K"] = float("nan")
    return res


@pytest.mark.parametrize("res, why", [(fixture(random=0.6), "random control"),
                                      (repeated_site(), "repeats a site"), (extra_row(), "distinct layouts"),
                                      (long_layout(), "repeats a site"), (nan_pooled(), "non-finite"),
                                      (fixture(certs={1: 1, 2: 1, 4: 0.5, 8: 0.2}), "median certainty")])
def test_validity_refuses(res, why):
    cs = type("CS", (), {"T": np.zeros((1, 9, 22, 22))})()
    with pytest.raises(f68.Invalid, match=why):
        f68.validity(res, None, None, cs)


def caseset(readings, T=0.0):
    a = {"readings": np.array(readings, float), "T": np.full(2, T, np.float32), "tag": np.array(["x", "x"])}
    return type("CS", (), {"a": a, "readings": a["readings"]})()


def test_same_set_tolerates_last_bits_only_on_readings():
    assert f68.same_set(caseset([1.0, 2.0 + 5e-5]), caseset([1.0, 2.0]), "ref") == pytest.approx(5e-5)
    with pytest.raises(f68.Invalid, match="readings"):
        f68.same_set(caseset([1.0, 2.001]), caseset([1.0, 2.0]), "ref")
    with pytest.raises(f68.Invalid, match="T differs"):
        f68.same_set(caseset([1.0, 2.0], T=1e-7), caseset([1.0, 2.0]), "ref")
