"""Tests for G109 sensor-variant builder (identical-arrays check, nobur, and per-variant seeds)."""
import numpy as np
from test_bench import synthetic

from gates.g109 import variants as v
from opentsense.bench.cases import CaseSet


def test_non_sensor_identical_fails_when_T_changes():
    cs = synthetic()
    child = v.ideal_variant(cs, v.uniform_sites(cs, 4), v.variant_seed("g71", "u4"))
    assert v.non_sensor_identical(cs, child)
    tampered = CaseSet({**child.a, "T": child.T + np.float32(1e-3)})
    assert not v.non_sensor_identical(cs, tampered)


def test_nobur_has_no_sensor_on_buried_die():
    cs = synthetic()
    s = v.nobur_sites(cs, 8)
    assert len(s) == 8 and not cs.buried[s[:, 0]].any()


def test_variant_seeds_differ_per_name():
    names = ("u4", "u8", "u16", "nobur8", "keepout8")
    seeds = [v.variant_seed("g71", n) for n in names]
    assert len(set(seeds)) == len(names)
    assert v.variant_seed("g71", "u8") != v.variant_seed("s2", "u8")
