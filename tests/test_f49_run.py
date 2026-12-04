"""Unit tests for F49's sealed runner logic (synthetic data; never opens real test programs)."""
import numpy as np

from gates.f49 import run as f49


def _gate(peak, pow_rel):
    return {d: {"peak_err_K": peak, "pow_rel": pow_rel} for d in f49.DRAM_DIES}


def test_verdict_rules():
    ok = {"a": True, "b": True}
    assert f49.verdict(ok, _gate(0.5, 0.35)) == "PASS"          # bars are inclusive
    assert f49.verdict(ok, _gate(0.51, 0.1)) == "FAIL"
    assert f49.verdict(ok, _gate(0.1, 0.36)) == "FAIL"
    assert f49.verdict({"a": True, "b": False}, _gate(0.1, 0.1)) == "INCONCLUSIVE"
    assert f49.verdict(ok, _gate(np.nan, 0.1)) == "INCONCLUSIVE"


def test_one_die_over_the_bar_fails():
    g = _gate(0.1, 0.1)
    g["d7"] = {"peak_err_K": 0.6, "pow_rel": 0.1}
    assert f49.verdict({"a": True}, g) == "FAIL"


def test_verdict_without_scores_is_inconclusive():
    assert f49.verdict({"g81f": False}, None) == "INCONCLUSIVE"


def test_complete_needs_every_test_program_and_finite_values():
    dies = list(f49.DRAM_DIES) + ["base"]
    groups = np.array(["p", "p", "q", "q"])
    v = np.ones((4, len(dies)))
    per = {"peak_err_K": v, "pow_rel": v.copy()}
    assert f49.complete(per, groups, dies, ["p", "q"])
    assert not f49.complete(per, groups, dies, ["p", "q", "r"])      # a test program not scored
    per["pow_rel"][2, 3] = np.nan
    assert not f49.complete(per, groups, dies, ["p", "q"])
    per["pow_rel"][2, 3] = 1.0
    per["peak_err_K"][0, -1] = np.nan                                  # base die is not gated
    assert f49.complete(per, groups, dies, ["p", "q"])


def test_test_score_is_mean_of_group_medians():
    groups = np.array(["p", "p", "p", "q", "q", "q"])
    peak = np.array([[1.0], [2.0], [9.0], [4.0], [5.0], [6.0]])
    s = f49.test_score({"peak_err_K": peak, "pow_rel": peak / 10}, groups, ["d0"])
    assert np.isclose(s["d0"]["peak_err_K"], (2.0 + 5.0) / 2)
    assert np.isclose(s["d0"]["pow_rel"], 0.35)


def test_replay_equal(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    np.savez(a / "p.npz", x=np.arange(3.0))
    np.savez(b / "p.npz", x=np.arange(3.0))
    assert f49.replay_equal(a, b, ["p"])
    np.savez(b / "p.npz", x=np.arange(3.0) + 1e-15)
    assert not f49.replay_equal(a, b, ["p"])
