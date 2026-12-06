"""Tests for F60's resistance-scaling check (gates/f60/evaluate.py)."""
import math
import os

import pytest

from gates.f60 import evaluate as f60


def _log(k, drop=None, r0_change=None):
    lines = []
    for n, r0 in f60.TECH_R.items():
        if n == drop:
            continue
        r = r0 if n != r0_change else r0 * 1.01
        f = k if int(n[1]) <= 3 else math.sqrt(k)
        lines.append(f"SCALED {n} {r!r} -> {r * f!r}")
    return "\n".join(lines) + "\n"


def test_scaled_ok_accepts_the_registered_split():
    assert f60.scaled_ok(_log(10), 10)
    assert f60.scaled_ok(_log(1), 1)


def test_scaled_ok_rejects_a_missing_layer_wrong_factor_or_other_tech():
    assert not f60.scaled_ok(_log(10, drop="V7"), 10)
    assert not f60.scaled_ok(_log(10), 3)
    assert not f60.scaled_ok(_log(10, r0_change="M2"), 10)


REAL = "gates/f60/dry/blind_both/ibex/k10/def/ir.log"


@pytest.mark.skipif(not os.path.exists(REAL), reason="dry output not present")
def test_scaled_ok_on_a_real_log():
    log = open(REAL).read()
    assert f60.scaled_ok(log, 10) and not f60.scaled_ok(log, 30)
