"""Tests for G110 unseen-stack contract: FixedPrior, nominal_bins, zero-train sealing, and dry-script source check."""
from pathlib import Path

import numpy as np
import pytest
from test_bench import synthetic

from gates.g110 import unseen
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import FixedPrior, FixedTikhonov

ROOT = Path(__file__).resolve().parents[1]


def test_fixed_prior_zero_cov_returns_R_mu():
    cs = synthetic()
    tr, te = cs.idx("train"), cs.idx("test")
    mu = cs.P[tr].mean(0).ravel().astype(np.float64)
    est = FixedPrior("nominal", mu, np.zeros((len(mu), len(mu)))).fit(cs, np.empty(0, int))
    out = est.predict(cs.public(te))
    want_T = (mu @ cs.R.astype(np.float64).reshape(len(mu), -1)).reshape(cs.T.shape[1:])
    assert np.allclose(out["T"], want_T[None], rtol=1e-12, atol=1e-12)
    assert np.allclose(out["P"], mu.reshape(cs.P.shape[1:])[None], rtol=1e-12, atol=1e-12)


def test_fixed_tikhonov_fits_without_train_cases():
    cs = synthetic()
    tr, te = cs.idx("train"), cs.idx("test")
    mu = cs.P[tr].mean(0).ravel().astype(np.float64)
    out = FixedTikhonov("tikhonov_nominal", mu).fit(cs, np.empty(0, int)).predict(cs.public(te))
    assert out["T"].shape == cs.T[te].shape and np.isfinite(out["T"]).all() and np.isfinite(out["P"]).all()


S2 = ROOT / "gates/g109/runs/gated/s2.npz"


@pytest.mark.skipif(not S2.exists(), reason="needs G109's local S2 case set")
def test_nominal_bins_s2_dram_within_5pct_of_train_mean_and_base_uniform():
    cs = CaseSet.load(S2)
    tr = cs.idx("train")
    assert "test" not in cs.split[tr]
    nom = unseen.nominal_bins("s2")
    assert np.allclose(nom[:-1], cs.P[tr].mean(0)[:-1], rtol=0.05)
    assert nom[-1].max() / nom[-1].min() <= 4.0 + 1e-9      # base: uniform density, bins differ only in area
    assert abs(nom[-1].sum() / cs.P[tr, -1].sum(-1).mean() - 1) < 0.05


def test_score_zero_train_refuses_test_indices():
    cs = synthetic()
    mu = np.ones(cs.P.shape[1] * cs.P.shape[2])
    est = FixedPrior("nominal", mu, np.zeros((len(mu), len(mu))))
    with pytest.raises(ValueError, match="test"):
        unseen.score_zero_train(cs, [est], cs.idx("test"))


def test_unseen_dry_never_mentions_s4_npz():
    text = (ROOT / "gates/g110/dry/unseen_dry.py").read_text(encoding="utf-8")
    assert "s4.npz" not in text
