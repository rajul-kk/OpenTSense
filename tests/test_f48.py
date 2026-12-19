"""Unit tests for F48 gated evaluator (L76 synthetic PASS, FAIL, INVALID checks)."""
from gates.f48 import run as f48


def _rows(b1_ss=-1.0, b1_ff=-3.0, b1_tt=0.05, b2_tt=0.20, b2_ss=0.10, b2_ff=0.75, bad_val=None):
    rows = []
    for h, g1, g2 in (("tt", b1_tt, b2_tt), ("ss", b1_ss, b2_ss), ("ff", b1_ff, b2_ff)):
        matched = 0.10
        loco = matched + g2
        field = loco - g1
        rows += [
            {"profile": "ihp_ring", "held_out": h, "arm": "matched", "estimator": "ridge_map", "tag": "all", "value": matched},
            {"profile": "ihp_ring", "held_out": h, "arm": "matched", "estimator": "mlp", "tag": "all", "value": matched + 0.05},
            {"profile": "ihp_ring", "held_out": h, "arm": "loco", "estimator": "ridge_map", "tag": "all", "value": bad_val if (bad_val is not None and h == "ss") else loco},
            {"profile": "ihp_ring", "held_out": h, "arm": "loco", "estimator": "mlp", "tag": "all", "value": loco + 0.05},
            {"profile": "ihp_ring", "held_out": h, "arm": "loco", "estimator": "field_model", "tag": "all", "value": field},
        ]
    return rows


def test_f48_bar1_pass_bar2_expected_ff_fail():
    v = f48.evaluate(_rows())
    assert v["bar1_verdict"] == "PASS"
    assert v["bar1"]["tt"]["pass"] is None
    assert v["bar2_verdicts"] == {"tt": "PASS", "ss": "PASS", "ff": "FAIL"}


def test_f48_bar1_fail():
    v = f48.evaluate(_rows(b1_ss=0.01))
    assert v["bar1_verdict"] == "FAIL"


def test_f48_invalid_nan():
    v = f48.evaluate(_rows(bad_val=float("nan")))
    assert v["bar1_verdict"] == "INVALID"
    assert v["invalid_reasons"]
