"""F74's leakage tier step (gates/f74/leak.py) on open development data only: G109's g71 set and G95's shipped case."""
import numpy as np
import pytest

from gates.f74 import leak
from gates.f74.dry import devref
from opentsense.bench.cases import CaseSet
from opentsense.bench.readings import ambient_K, read_chip
from opentsense.thermal import electrothermal as et


@pytest.fixture(scope="module")
def g71():
    return CaseSet.load(devref.BASE)


def test_bin_operator_gives_bin_mean_temperatures(g71):
    tr = g71.idx("train")[:20]
    blk = leak.bin_operator(g71.R.astype(float))
    pred = g71.P[tr].reshape(len(tr), -1) @ blk.T
    true = g71.T[tr].reshape(len(tr), 2, 10, 6, 10, 6).mean((3, 5)).reshape(len(tr), -1)
    err = np.abs(pred - true)            # bins with power concentrated inside them differ most
    assert np.median(err) < 0.3 and err.max() < 0.1 * true.max()


def test_scale_bracket_reproduces_g95_margin():
    with np.load(leak.G95) as d:
        c = {k: d[k] for k in d.files}
    assert float(c["T_amb_K"]) == leak.T_AMB_K
    lo, hi = leak.scale_bracket(c["R"], c["dyn"], lambda s: et.LeakModel(c["temps_C"], c["leak"], c["tile"],
                                                                       len(c["dyn"]), s), hi=1e6)
    assert np.sqrt(lo * hi) == pytest.approx(1 / float(c["f_nominal"]), rel=2e-3)


def test_apply_adds_leakage_and_reads_hot(g71):
    keep = np.r_[g71.idx("train"), g71.idx("test")[:4]]
    cs = CaseSet({k: v[keep] if np.ndim(v) and v.shape[0] == g71.N and k != "R" else v for k, v in g71.a.items()})
    hot = leak.apply(cs)
    leak_W = hot.P - hot.P_dyn
    assert (leak_W > 0).all() and np.array_equal(hot.P_dyn, cs.P)
    assert (hot.T >= cs.T).all() and (hot.T > cs.T).any()
    assert (hot.runaway_scale > 1).all() and (hot.runaway_scale <= hot.runaway_scale_hi).all()
    assert hot.stack_id == "g71_3d_hot" and ambient_K(hot) == leak.T_AMB_K
    assert np.isfinite(read_chip(hot, "ideal_gauss", 7403)[0].readings).all()
