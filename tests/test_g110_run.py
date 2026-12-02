"""Unit tests for G110 sealed runner logic (never opens real sealed test splits or s4.npz)."""
import numpy as np
from test_bench import synthetic

from gates.g110 import run as g110_run


def test_classify_contrast_rules():
    assert g110_run.classify_contrast({"diff": 0.02, "ci95": [0.01, 0.03]}, floor_sd=0.01) == "ties"
    assert g110_run.classify_contrast({"diff": 0.05, "ci95": [0.01, 0.09]}, floor_sd=0.01) == "holds"
    assert g110_run.classify_contrast({"diff": 0.05, "ci95": [-0.01, 0.11]}, floor_sd=0.01) == "inconclusive"
    assert g110_run.classify_contrast({"diff": -0.5, "ci95": [-0.8, -0.2]}, floor_sd=None) == "holds"
    assert g110_run.classify_contrast({"diff": -0.1, "ci95": [-0.3, 0.1]}, floor_sd=None) == "inconclusive"


def test_holm_adjust_monotonic_and_bounded():
    adj = g110_run.holm_adjust([0.04, 0.005, 0.2, 0.02])
    assert np.allclose(adj, [0.08, 0.02, 0.2, 0.06])


def test_mlp3_group_medians_matches_seed_average():
    groups = np.array(["g0", "g0", "g1", "g1"])
    per = {
        "mlp": {"peak_err_K": np.array([[0.0, 1.0], [0.0, 3.0], [0.0, 10.0], [0.0, 12.0]])},
        "mlp_s1": {"peak_err_K": np.array([[0.0, 2.0], [0.0, 4.0], [0.0, 11.0], [0.0, 13.0]])},
        "mlp_s2": {"peak_err_K": np.array([[0.0, 3.0], [0.0, 5.0], [0.0, 12.0], [0.0, 14.0]])},
    }
    gm = g110_run.mlp3_group_medians(per, "peak_err_K", 1, groups)
    assert np.isclose(gm["g0"], 3.0) and np.isclose(gm["g1"], 12.0)


def test_score_seen_and_cva6_on_synthetic():
    cs = synthetic()
    names = ("average", "ridge_map", "ridge_map_a10000")
    meta, per, grp, dies, fitted = g110_run._score_seen(cs, names, split="test", return_fitted=True)
    assert len(grp) == len(cs.idx("test")) and dies == [str(d) for d in cs.dies]
    assert set(meta["estimators"]) == set(names)
    cmeta, cper, _, _ = g110_run._score_cva6(cs, fitted, names)
    assert cmeta["case_set"]["corner"] == "FF" and set(cper) == set(names)
    assert np.isfinite(per["ridge_map"]["peak_err_K"]).all()
