"""bench.report: bench.score plus learned estimators and EXTRA, with bench.score's own numbers unchanged."""
import json

import numpy as np
import pytest
from test_bench import synthetic

from opentsense.bench import report, score


def test_extra_exact():
    T = np.zeros((1, 1, 4, 4)); T[0, 0, 1, 1] = 2.0
    H = np.zeros((1, 1, 4, 4)); H[0, 0, 3, 1] = 1.5
    e = report.extra(T, H)
    assert e["max_err_K"][0, 0] == pytest.approx(2.0) and e["peak_rel"][0, 0] == pytest.approx(0.25)


def test_report_keeps_score_and_adds_extra(tmp_path):
    cs = synthetic()
    ref, ref_per = score.score(cs, ["average", "field_model"], n_boot=200)
    cs.save(tmp_path / "c.npz")
    assert report.main([str(tmp_path / "c.npz"), "--estimators", "average,field_model", "--out", str(tmp_path / "o"),
                        "--n-boot", "200"]) is None
    res = json.load(open(tmp_path / "o" / "result.json"))
    per = np.load(tmp_path / "o" / "per_case.npz")
    for n in ("average", "field_model"):
        for k in ref_per[n]:
            np.testing.assert_array_equal(per[f"{n}/{k}"], ref_per[n][k])
        s = res["estimators"][n]["summary"]["bot"]["all"]
        assert s["peak_err_K"] == ref["estimators"][n]["summary"]["bot"]["all"]["peak_err_K"]
        assert s["max_err_K"]["mean_group_median"] >= s["peak_err_K"]["mean_group_median"]
        assert 0 < s["peak_rel"]["mean_group_median"] < 1
    assert res["comparisons"] == json.loads(json.dumps(ref["comparisons"]))


def test_report_takes_learned_estimators():
    res, _ = report.score(synthetic(), ["average", "ridge_map"], n_boot=200)
    s = lambda e: res["estimators"][e]["summary"]["bot"]["all"]["peak_err_K"]["mean_group_median"]
    assert s("ridge_map") < s("average")


def test_report_takes_an_iterator_and_refuses_what_score_refuses():
    from opentsense.bench.estimators import REGISTRY
    cs = synthetic()
    res, _ = report.score(cs, iter(["average"]), n_boot=10)
    assert "max_err_K" in res["estimators"]["average"]["summary"]["bot"]["all"]
    with pytest.raises(ValueError, match="keys must be names"):
        report.score(cs, ["average"], n_boot=10, estimators={"field_model": REGISTRY["field_model"]()})
