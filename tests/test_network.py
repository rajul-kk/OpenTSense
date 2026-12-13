"""The own sparse thermal network (opentsense.thermal.network) on small synthetic stacks."""
import numpy as np
import pytest
import yaml

from opentsense.stack import model
from opentsense.thermal import network as nw

DIES = ("bottom", "upper")


def _stack(tmp_path, patch=None, **sink):
    """Two dies and a bond; `patch` (x, y, w, h um) puts silicon in an air die on a 6 x 6 grid."""
    die = {"material": "air", "regions": [{"material": "silicon", "rect_um": list(patch)}]} \
        if patch else {"material": "silicon", "regions": []}
    doc = {"name": "t", "size_um": [6.0, 6.0], "grid": [6, 6] if patch else [2, 2], "ambient_K": 300.0,
           "heat_sink": {"htc": 1e5, **sink},
           "materials": {"silicon": {"k": 130.0, "cv": 1.6e6}, "air": {"k": 0.026, "cv": 1200.0},
                         "bond": {"k": 1.5, "cv": 2e6}},
           "layers": [{"name": "upper", "thickness_um": 50.0, "die": True, "source_um": 2.0, "n_sub": 2, **die},
                      {"name": "bond", "material": "bond", "thickness_um": 10.0, "n_sub": 2},
                      {"name": "bottom", "thickness_um": 100.0, "die": True, "source_um": 2.0,
                       "source_side": "top", "n_sub": 2, **die}]}
    p = tmp_path / "stack.yaml"
    p.write_text(yaml.safe_dump(doc), encoding="utf-8", newline="\n")
    return model.load(p)


def test_uniform_power_rise_is_the_series_sum_of_plane_resistances(tmp_path):
    st = _stack(tmp_path)
    net = nw.Network(st)
    R = nw.tile_operator(net, DIES)
    a_cell = 9e-12
    planes = list(st.sublayers())
    for k, die in enumerate(DIES):
        rows = slice(4 * k, 4 * k + 4)
        rise = R[rows, rows].sum(axis=1)  # 1 W in every tile of this die: no lateral flow, one column per tile
        p = net.src[die]
        want = sum(th * 1e-6 / st.materials[l.material].k for l, _, th in planes[p:]) / a_cell + 1 / (st.htc * a_cell)
        # the other die's tiles carry no power here, so only planes from this die's source to the sink count
        assert rise == pytest.approx(np.full(4, want), rel=1e-9)


def test_operator_has_interface_nodes_symmetry_and_positive_entries(tmp_path):
    st = _stack(tmp_path, (2.0, 2.0, 2.0, 2.0))
    net = nw.Network(st)
    assert net.n > (len(list(st.sublayers())) + 1) * 36  # silicon/air edges got interface nodes
    assert len(set(map(str, net.mat))) == 4  # every edge is one material: silicon, air, bond, the sink film
    R = nw.tile_operator(net, DIES, (2, 4, 2, 4))
    assert R.shape == (8, 8) and R.min() > 0
    assert np.abs(R - R.T).max() < 1e-9 * R.max()


def test_tiles_follow_the_material_map_rows(tmp_path):
    net = nw.Network(_stack(tmp_path, (0.0, 0.0, 6.0, 2.0)))  # silicon in rows 0-1 (low y), air above
    d = np.diag(nw.tile_operator(net, ("upper",)))
    assert d[0] < d[30] / 3  # row 0 sits on silicon, row 5 on air


def test_second_sink_is_refused(tmp_path):
    with pytest.raises(ValueError, match="one heat sink"):
        nw.Network(_stack(tmp_path, opposite_htc=10.0))
