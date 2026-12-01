"""Estimator interface and the first entries."""
import numpy as np
from scipy.linalg import cho_factor, cho_solve

from ..estimate import regularise
from ..estimate.field_model import GaussianField


class Estimator:
    name = "base"

    def fit(self, cs, idx):
        return self

    def predict(self, pub):
        raise NotImplementedError


class Average(Estimator):
    """Training-mean field and power; ignores the readings. The floor every estimator must beat."""
    name = "average"

    def fit(self, cs, idx):
        self.T = cs.T[idx].mean(0)
        self.P = cs.P[idx].mean(0) if cs.has_power else None
        return self

    def predict(self, pub):
        n = len(pub.readings)
        return {"T": np.broadcast_to(self.T, (n,) + self.T.shape).copy(),
                "P": None if self.P is None else np.broadcast_to(self.P, (n,) + self.P.shape).copy()}


class FieldModel(Estimator):
    """GaussianField on the stacked die fields, conditioned on the readings (temperature only)."""
    name = "field_model"

    def __init__(self, energy=0.9999, gf=None):
        """gf: a GaussianField already fitted on the same training fields, reused."""
        self.energy, self.prefit = energy, gf

    def fit(self, cs, idx):
        self.shape = cs.T.shape[1:]
        X = cs.T[idx].reshape(len(idx), -1)
        if self.prefit is None:
            self.gf = GaussianField(energy=self.energy).fit(X)
            return self._sensors(cs)
        g = self.prefit
        if g.n != X.shape[1] or g.n_train != len(X) or not np.allclose(g.mu, X.mean(0, dtype=np.float64)):
            raise ValueError("the given field was not fitted on this case set's training fields")
        self.gf = g
        return self._sensors(cs)

    def _sensors(self, cs):
        self.S = cs.flat_sensors
        return self

    def predict(self, pub):
        post = self.gf.posterior(self.S, pub.readings, pub.noise_K)
        return {"T": post.mean.reshape((-1,) + self.shape), "P": None}


class LinearPower(Estimator):
    """Shared set-up for binned-power estimators: training-mean power mu, flat R and H = R at the sensors."""

    def fit(self, cs, idx):
        if not (cs.has_power and cs.has_R):
            raise ValueError(f"{self.name} needs P and R in the case set")
        self.Ptrain = cs.P[idx].reshape(len(idx), -1).astype(np.float64)
        self.mu = self.Ptrain.mean(0)
        R = cs.R.astype(np.float64)
        self.R = R.reshape(R.shape[0], -1)                     # (D*nb, D*ny*nx)
        self.H = self.R[:, cs.flat_sensors].T                   # (m, D*nb)
        self.shape, self.nb = cs.T.shape[1:], cs.P.shape[2]
        return self

    def output(self, p):
        """Power vectors (n, D*nb) -> the estimator's prediction dict."""
        D = self.shape[0]
        return {"T": (p @ self.R).reshape((-1,) + tuple(self.shape)), "P": p.reshape(-1, D, self.nb)}


class BayesPower(LinearPower):
    """Cross-die Bayesian power recovery (G42/G73): Gaussian power prior, posterior mean, T = R p."""
    name = "bayes_power"

    def __init__(self, shrink=1e-3):
        self.shrink = shrink

    def fit(self, cs, idx):
        super().fit(cs, idx)
        C = np.cov(self.Ptrain, rowvar=False)
        self.C = C + self.shrink * np.trace(C) / len(C) * np.eye(len(C))
        self.HC = self.H @ self.C                               # (m, D*nb); fixed across cases
        self.HCH = self.HC @ self.H.T
        return self

    def posterior_power(self, pub):
        K = self.HCH + pub.noise_K ** 2 * np.eye(len(self.H))
        Gt = cho_solve(cho_factor(K), self.HC)                  # K^-1 H C, the gain transposed
        return self.mu + (pub.readings - self.H @ self.mu) @ Gt

    def predict(self, pub):
        return self.output(self.posterior_power(pub))


class Tikhonov(LinearPower):
    """Regularised inversion about the training-mean power (G77), lambda chosen per case by `rule`."""
    SHORT = {"gcv": "gcv", "upre": "upre", "discrepancy": "dp", "lcurve": "lc"}
    REFERENCES = ("model", "readings")

    def __init__(self, rule="gcv", sigma_scale=1.0, reference="model"):
        """sigma_scale: the noise level the rule is told, as a multiple of the true one."""
        if rule not in regularise.RULES:
            raise ValueError(f"unknown rule {rule!r}; expected one of {regularise.RULES}")
        if not sigma_scale > 0:
            raise ValueError("sigma_scale must be positive")
        if reference not in self.REFERENCES:
            raise ValueError(f"unknown reference {reference!r}; expected one of {self.REFERENCES}")
        self.rule, self.sigma_scale, self.reference = rule, float(sigma_scale), reference
        self.name = (f"ridge_{self.SHORT[rule]}" + ("" if sigma_scale == 1 else f"_s{sigma_scale:g}")
                     + ("" if reference == "model" else "_ref"))

    def fit(self, cs, idx):
        super().fit(cs, idx)
        self.svd = regularise.Svd.of(self.H)
        self.y0 = self.H @ self.mu if self.reference == "model" else cs.readings[idx].astype(np.float64).mean(0)
        return self

    def solve(self, pub):
        """(power vectors (n, D*nb), the per-case lambda the rule picked); G77 reports the lambdas."""
        b = pub.readings - self.y0
        lam = regularise.choose(self.rule, self.svd, b, sigma=pub.noise_K * self.sigma_scale)[0]
        return self.mu + regularise.solve(self.svd, b, lam), lam

    def predict(self, pub):
        return self.output(self.solve(pub)[0])


class Inverted(BayesPower):
    """Deliberately wrong (G84 bar (b)): bayes_power with the sign of its update flipped, p = mu - G (y - H mu)."""
    name = "inverted"

    def predict(self, pub):
        return self.output(2 * self.mu - self.posterior_power(pub))


_FACTORIES = [Average, FieldModel, BayesPower, Inverted]
_FACTORIES += [lambda r=rule: Tikhonov(r) for rule in regularise.RULES]
# G77's wrong-sigma runs: each rule that uses sigma, told half and twice the true noise level
_FACTORIES += [lambda r=rule, k=k: Tikhonov(r, k) for rule in regularise.NEEDS_SIGMA for k in (0.5, 2.0)]
# G77's lead: every rule against the training readings
_FACTORIES += [lambda r=rule: Tikhonov(r, reference="readings") for rule in regularise.RULES]
REGISTRY = {f().name: f for f in _FACTORIES}
