import numpy as np

from gates.f79 import range_proof as rp
from opentsense.power.leaklib import TEMPS
from opentsense.stack import model
from opentsense.thermal import electrothermal as et, network


def test_material_parts_rebuild_the_network_matrix():
    net = network.Network(model.load(rp.STACK))
    Ls, film, S, M = rp.parts(net)
    A = net.matrix()
    assert abs(film + S + sum(Ls.values()) - A).max() <= 1e-12 * abs(A).max()
    assert M.shape == (net.nx * net.ny, net.n) and M.sum() == net.nx * net.ny
    assert {m: Ls[m].nnz > 0 for m in rp.MATS} == dict.fromkeys(rp.MATS, True)


def test_leak_excess_bounds_a_fine_scan_on_knotted_tables():
    L = np.exp(np.cumsum([[0, 3.0, 0.05, 3.0, 0.05]] * 3, axis=1)) * 1e-9  # steep then flat: concave at the knots
    lk = et.LeakModel(TEMPS, L, np.arange(3), 3, 1.0)
    T0 = np.array([300.0, 350.0, 420.0])
    lo, hi = T0 - 40, T0 + 40
    slope = (lk.tiles(T0 + 1e-3) - lk.tiles(T0 - 1e-3)) / 2e-3
    bound = rp.leak_excess(lk.tiles, T0, slope, lo, hi)
    scan = np.max([lk.tiles(lo + f * 80) - lk.tiles(T0) - slope * (f * 80 - 40) for f in np.linspace(0, 1, 2001)], axis=0)
    assert np.all(bound >= scan * (1 - 1e-9))
