"""G110 estimators: fits read only the training cases (L23), and the learned maps beat the floor while the
over-smoothed control does not."""
import numpy as np
import pytest
from test_bench import synthetic

from opentsense.bench import metrics
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY, group_folds


@pytest.mark.parametrize("name", ["bayes_lw", "bayes_ref", "ridge_map", "mlp"])
def test_fit_reads_only_training_cases(name):
    cs = synthetic()
    tr, te = cs.idx("train"), cs.idx("test")
    a = dict(cs.a)
    out = np.setdiff1d(np.arange(cs.N), tr)
    a["T"], a["P"], a["readings"] = a["T"].copy(), a["P"].copy(), a["readings"].copy()
    a["T"][out], a["P"][out], a["readings"][out] = np.nan, np.nan, np.nan
    blind = CaseSet.__new__(CaseSet)
    blind.a = a                                    # skip validate(): the NaNs are the point
    want = REGISTRY[name]().fit(cs, tr).predict(cs.public(te))
    got = REGISTRY[name]().fit(blind, tr).predict(cs.public(te))
    assert np.array_equal(want["T"], got["T"]) and np.array_equal(want["P"], got["P"])


def test_learned_beat_average_and_the_control_does_not():
    cs = synthetic()
    tr, te = cs.idx("train"), cs.idx("test")

    def peak(name):
        out = REGISTRY[name]().fit(cs, tr).predict(cs.public(te))
        return metrics.per_case(cs.T[te], out["T"], 50.0)["peak_err_K"].mean()

    avg = peak("average")
    assert peak("ridge_map") < 0.6 * avg and peak("mlp") < 0.6 * avg       # measured 0.51 and 0.33 x avg
    assert peak("ridge_map_a10000") > 0.9 * avg                              # measured 1.00 x avg


def test_group_folds_keep_groups_whole():
    g = np.repeat(np.array([f"p{i}" for i in range(12)]), 3)
    f = group_folds(g)
    assert all(len(set(f[g == x])) == 1 for x in set(g)) and sorted(np.bincount(f)) == [6, 6, 6, 9, 9]
