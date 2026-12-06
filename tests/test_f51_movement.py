"""Tests for F51 part (b)'s dry movement statistics (gates/f51/dry/movement.py)."""
import numpy as np
import pytest

from gates.f51.dry import movement as mv
from opentsense.bench.cases import CaseSet


def _T():
    """Three 2 x 4 fields (non-square, off-corner peak, so a row/column swap fails): case 0 peaks at (0, 0), case 1 at (1, 2),
    case 2 is case 0 at half level."""
    a = np.zeros((2, 4)); a[0, 0] = 2.0; a[1, 2] = 1.0
    b = np.zeros((2, 4)); b[1, 2] = 3.0; b[0, 0] = 0.5
    return np.stack([a, b, a * 0.5])


def test_pair_stats_displacement_cooling_and_drop():
    st = mv.pair_stats(_T(), np.array([0, 0, 1]), np.array([1, 2, 0]), cell_um=100.0)
    assert st["disp_mm"] == pytest.approx([np.hypot(1, 2) * 0.1, 0.0, np.hypot(1, 2) * 0.1])
    assert st["cool_spatial_K"] == pytest.approx([3.0 - 0.5, 0.0, 2.0 - 1.0])   # asymmetric in (i, j)
    assert st["drop_raw_K"] == pytest.approx([2.0 - 0.5, 1.0, 3.0 - 1.0])        # level change cools in place


def test_pairs_classes_keep_idle_out_of_within_and_split_its_directions():
    g = np.array(["a", "a", "b", "idle", "idle"])
    get = lambda k: set(zip(*map(np.ndarray.tolist, mv.pairs(g, k))))
    assert get("within") == {(0, 1), (1, 0)}
    assert get("switch") == {(0, 2), (2, 0), (1, 2), (2, 1)}
    assert get("to_idle") == {(i, j) for i in (0, 1, 2) for j in (3, 4)}
    assert get("from_idle") == {(j, i) for i in (0, 1, 2) for j in (3, 4)}
    with pytest.raises(ValueError):
        mv.pairs(g, "idle_onoff")


def test_active_program_is_the_non_idle_side():
    g = np.array(["a", "idle"])
    assert mv.active_program(g, np.array([1]), np.array([0]), "from_idle").tolist() == ["a"]
    assert mv.active_program(g, np.array([0]), np.array([1]), "to_idle").tolist() == ["a"]


def test_aggregate_is_mean_over_programs_of_per_program_quantiles():
    v = np.array([0.0, 2.0, 10.0, 10.0, 10.0, 10.0])
    g = np.array(["a", "a", "b", "b", "b", "b"])
    out = mv.aggregate(v, g)
    assert out["median"] == pytest.approx((1.0 + 10.0) / 2)
    assert out["p90"] == pytest.approx((np.percentile([0.0, 2.0], 90) + 10.0) / 2)
    assert (out["programs"], out["pairs"]) == (2, 6)


def test_die_hops_counts_changes_of_the_hottest_die():
    T = np.zeros((2, 2, 1, 3)); T[0, 0, 0, 2] = 1.0; T[1, 1, 0, 1] = 1.0
    assert mv.die_hops(T, np.array([0, 0]), np.array([1, 0])) == pytest.approx(0.5)


def test_measure_uses_the_named_die_and_aggregates_per_active_program():
    T = np.zeros((4, 2, 2, 4))
    T[:, 1] = _T()[[0, 1, 0, 2]]           # die "base" carries the fields; die "top" stays flat
    d = {"T": T, "group": np.array(["a", "b", "a", "idle"]), "dies": ["top", "base"], "cell_um": 100.0}
    out = mv.measure(d, "base", "from_idle")
    assert (out["disp_mm"]["programs"], out["disp_mm"]["pairs"]) == (2, 3)
    assert out["disp_mm"]["p90"] == pytest.approx(np.hypot(1, 2) * 0.1 / 2)   # program a moves 0, b moves once
    assert mv.measure(d, "top", "from_idle")["disp_mm"]["p90"] == 0.0         # the flat die gives no movement
    assert mv.measure(d, "base", "within")["disp_mm"]["p90"] == pytest.approx(0.0)


def test_load_traincal_drops_test_rows(tmp_path):
    n, D = 3, 1
    arrays = {"T": np.zeros((n, D, 2, 2)), "readings": np.zeros((n, 1)), "sensors": np.zeros((1, 3), int),
              "noise_K": 0.1, "split": np.array(["train", "cal", "test"]), "group": np.array(["a", "b", "c"]),
              "tag": np.array(["seen-group"] * 2 + ["unseen-workload"]), "dies": np.array(["base"]),
              "buried": np.array([False]), "cell_um": 500.0, "stack_id": "x"}
    CaseSet(arrays).save(tmp_path / "c.npz")
    d = mv.load_traincal(tmp_path / "c.npz")
    assert d["group"].tolist() == ["a", "b"] and len(d["T"]) == 2
