"""G110 estimators: learned maps from the readings (ridge, MLP) and the Ledoit-Wolf power prior.

Kept out of `estimators.py`, whose sha G104/G107/G108 pin. Score them with `score(..., estimators=NEW)` or by name
through `REGISTRY` here. sklearn is imported inside the fits: the package does not declare it.
"""
import numpy as np
from scipy.linalg import cho_factor, cho_solve

from .estimators import REGISTRY as BASE
from .estimators import BayesPower, Estimator


class BayesLW(BayesPower):
    """bayes_power with the Ledoit-Wolf covariance (analytic shrinkage) in place of the fixed 1e-3 shrink."""
    name = "bayes_lw"

    def fit(self, cs, idx):
        from sklearn.covariance import ledoit_wolf
        super().fit(cs, idx)
        self.C = ledoit_wolf(self.Ptrain)[0]
        self.HC = self.H @ self.C
        self.HCH = self.HC @ self.H.T
        return self


class BayesRef(BayesPower):
    """bayes_power updated about the training cases' mean readings instead of H mu, so the binned model's fixed error
    at each sensor (up to 2 K on g71's 10 x 10 bins) is not read as power. G77's `reference="readings"`
    applied to the Bayes posterior."""
    name = "bayes_ref"

    def fit(self, cs, idx):
        super().fit(cs, idx)
        self.y0 = cs.readings[idx].astype(np.float64).mean(0)
        return self

    def posterior_power(self, pub):
        K = self.HCH + pub.noise_K ** 2 * np.eye(len(self.H))
        return self.mu + (pub.readings - self.y0) @ cho_solve(cho_factor(K), self.HC)


def group_folds(groups, k=5, seed=0):
    """Fold index per case, whole groups per fold, groups shuffled by `seed` (protocol §3 grouped CV)."""
    g = np.unique(groups)
    fold_of = dict(zip(np.random.default_rng(seed).permutation(g), np.arange(len(g)) % k))
    return np.array([fold_of[x] for x in groups])


class ReadingsMap(Estimator):
    """Learned map from the readings to the flattened [T, P] of the training cases. Each config in `grid` is scored by
    grouped 5-fold CV inside train on the sum of the T and P squared errors, each block divided by its training
    variance; the best config is refitted on all of train. Subclasses give `grid`, `_fit` and `_apply`."""
    grid = ()

    def fit(self, cs, idx):
        self.shape, self.nb = tuple(cs.T.shape[1:]), (cs.P.shape[2] if cs.has_power else 0)
        X = cs.readings[idx].astype(np.float64)
        blocks = [cs.T[idx].reshape(len(idx), -1)] + ([cs.P[idx].reshape(len(idx), -1)] if self.nb else [])
        Y = np.hstack(blocks).astype(np.float64)
        self.nT = blocks[0].shape[1]
        self.w = np.concatenate([np.full(b.shape[1], 1 / max(b.var(0).sum(), 1e-30)) for b in blocks])
        fold = group_folds(cs.group[idx])
        err = [sum((((self._apply(self._fit(X[fold != f], Y[fold != f], c), X[fold == f]) - Y[fold == f]) ** 2)
                    * self.w).sum() for f in np.unique(fold)) for c in self.grid]
        self.config = self.grid[int(np.argmin(err))]
        self.model = self._fit(X, Y, self.config)
        return self

    def predict(self, pub):
        Y = self._apply(self.model, pub.readings.astype(np.float64))
        return {"T": Y[:, :self.nT].reshape((-1,) + self.shape),
                "P": Y[:, self.nT:].reshape(-1, self.shape[0], self.nb) if self.nb else None}


class RidgeMap(ReadingsMap):
    """Ridge regression on the standardised readings. A fixed `alpha` replaces the CV grid: `ridge_map_a10000`, the
    grid's top, is the over-smoothed near-miss control."""
    grid = tuple(np.logspace(-9, 4, 27))

    def __init__(self, alpha=None):
        if alpha is not None:
            self.grid = (float(alpha),)
        self.name = "ridge_map" + ("" if alpha is None else f"_a{alpha:g}")

    @staticmethod
    def _fit(X, Y, alpha):
        mx, sx, my = X.mean(0), X.std(0) + 1e-12, Y.mean(0)
        U, s, Vt = np.linalg.svd((X - mx) / sx, full_matrices=False)   # SVD, not normal equations: alpha reaches 1e-9
        return mx, sx, my, Vt.T @ ((s / (s ** 2 + alpha))[:, None] * (U.T @ (Y - my)))

    @staticmethod
    def _apply(m, X):
        mx, sx, my, B = m
        return my + ((X - mx) / sx) @ B


class MLP(ReadingsMap):
    """Two hidden layers (sklearn MLPRegressor) from the standardised readings to the principal components (99.99%
    energy, one common scale) of the variance-weighted targets. Grid: width x weight decay, fixed before any cal number."""
    grid = ((64, 1e-4), (64, 1e-2), (256, 1e-4), (256, 1e-2))

    def __init__(self, seed=0):
        self.seed = int(seed)
        self.name = "mlp" + ("" if seed == 0 else f"_s{seed}")

    def _fit(self, X, Y, cfg):
        from sklearn.neural_network import MLPRegressor
        mx, sx, my, sw = X.mean(0), X.std(0) + 1e-12, Y.mean(0), np.sqrt(self.w)
        _, s, Vt = np.linalg.svd((Y - my) * sw, full_matrices=False)
        k = int(np.searchsorted(np.cumsum(s ** 2) / (s ** 2).sum(), 0.9999)) + 1
        S = ((Y - my) * sw) @ Vt[:k].T
        ss = S.std() + 1e-12          # one scale for all modes, so the net's loss is CV's weighted MSE
        net = MLPRegressor((cfg[0], cfg[0]), alpha=cfg[1], max_iter=3000, random_state=self.seed)
        return mx, sx, my, sw, Vt[:k], ss, net.fit((X - mx) / sx, S / ss)

    @staticmethod
    def _apply(m, X):
        mx, sx, my, sw, V, ss, net = m
        return my + ((net.predict((X - mx) / sx).reshape(len(X), -1) * ss) @ V) / sw


NEW = {f().name: f for f in (BayesLW, BayesRef, RidgeMap, lambda: RidgeMap(1e4), MLP, lambda: MLP(1), lambda: MLP(2))}
REGISTRY = BASE | NEW
