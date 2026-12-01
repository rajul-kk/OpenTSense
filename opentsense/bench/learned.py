"""G110 estimators: learned maps from the readings (ridge, MLP) and the Ledoit-Wolf power prior."""
import numpy as np
from scipy.linalg import cho_factor, cho_solve

from ..estimate import regularise
from .estimators import REGISTRY as BASE
from .estimators import BayesPower, Estimator, Tikhonov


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
    """bayes_power updated about the training mean readings, so the bin model's error is not read as power."""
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
    """Learned map from the readings to the flattened [T, P] of the training cases."""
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
    """Ridge regression on the standardised readings."""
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
    """Two-layer MLP from the standardised readings to the principal components of the weighted targets."""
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


def _forward(est, cs):
    """LinearPower's R/H/shape/nb set-up without training power (estimators.py is sha-pinned)."""
    if not (cs.has_power and cs.has_R):
        raise ValueError(f"{est.name} needs P and R in the case set")
    est.R = cs.R.astype(np.float64).reshape(cs.R.shape[0], -1)
    est.shape, est.nb = cs.T.shape[1:], cs.P.shape[2]
    est.H = est.R[:, cs.flat_sensors].T


class FixedPrior(BayesPower):
    """BayesPower with a given (mu, C) prior and no training cases; C = 0 is the nominal floor R mu."""

    def __init__(self, name, mu, C):
        self.name, self._mu, self._C = name, np.asarray(mu, np.float64), np.asarray(C, np.float64)

    def fit(self, cs, idx):
        _forward(self, cs)
        self.mu, self.C = self._mu, self._C
        self.HC = self.H @ self.C
        self.HCH = self.HC @ self.H.T
        return self


class FixedTikhonov(Tikhonov):
    """Tikhonov GCV about a given power mean mu (y0 = H mu), no training cases."""

    def __init__(self, name, mu, rule="gcv"):
        super().__init__(rule=rule)
        self.name, self._mu = name, np.asarray(mu, np.float64)

    def fit(self, cs, idx):
        _forward(self, cs)
        self.mu, self.svd = self._mu, regularise.Svd.of(self.H)
        self.y0 = self.H @ self.mu
        return self
