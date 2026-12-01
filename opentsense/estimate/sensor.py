"""On-die temperature sensor model: what a real sensor reports for a true temperature (goal 12)."""
import zlib
from dataclasses import dataclass

import numpy as np

T_TRIM = 358.15     # trim (and reference) temperature, K: the junction limit the margins use


def chip_rng(name, chip_seed, salt):
    """One generator per (salt, sensor name, chip), so readings do not depend on which other sensors or chips exist."""
    return np.random.default_rng([salt, zlib.crc32(name.encode()), chip_seed])


@dataclass(frozen=True)
class Profile:
    offset_K: float     # 1-sigma per-sensor offset
    gain: float         # 1-sigma per-sensor slope error (relative)
    step_K: float       # quantisation step; 0 = none
    noise_K: float      # 1-sigma per-reading noise

    def total_sigma(self, T_abs):
        """The datasheet total sigma a user would enter for readings around T_abs (K)."""
        gain_K = self.gain * float(np.sqrt(np.mean((np.asarray(T_abs, float) - T_TRIM) ** 2)))
        return float(np.sqrt(self.offset_K ** 2 + gain_K ** 2 + self.step_K ** 2 / 12 + self.noise_K ** 2))


PROFILES = {
    "ideal_gauss": Profile(0.0, 0.0, 0.0, 0.1),
    "bjt_trimmed": Profile(0.13, 0.001, 0.0625, 0.02),
    "ring_osc": Profile(1.0, 0.01, 0.25, 0.1),
    "dts_1c": Profile(2.0, 0.02, 1.0, 0.1),
}


@dataclass(frozen=True)
class Correlation:
    xy_mm: np.ndarray       # (n, 2) sensor positions on their die
    die: np.ndarray         # (n,) die index; offsets on different dies are independent
    share: float            # share of the offset variance that is the smooth field, 0..1
    length_mm: float        # correlation length of the smooth field

    def cov(self):
        xy, die = np.asarray(self.xy_mm, float), np.asarray(self.die)
        d2 = ((xy[:, None, :] - xy[None, :, :]) ** 2).sum(-1)
        return np.exp(-d2 / (2 * self.length_mm ** 2)) * (die[:, None] == die[None, :])


@dataclass(frozen=True)
class Chip:
    """One chip's sensors: their fixed offsets and gain errors."""
    profile: Profile
    offset: np.ndarray
    gain: np.ndarray

    @classmethod
    def draw(cls, profile, n_sensors, rng, corr=None):
        p = PROFILES[profile] if isinstance(profile, str) else profile
        off, gain = rng.normal(0.0, p.offset_K, n_sensors), rng.normal(0.0, p.gain, n_sensors)
        if corr is not None:
            if not (0 <= corr.share <= 1 and corr.length_mm > 0 and np.shape(corr.xy_mm) == (n_sensors, 2)
                    and len(corr.die) == n_sensors):
                raise ValueError("need 0 <= share <= 1, length_mm > 0 and one (x, y) and die per sensor")
            L = np.linalg.cholesky(corr.cov() + 1e-10 * np.eye(n_sensors))
            smooth = L @ rng.spawn(1)[0].normal(0.0, p.offset_K, n_sensors)
            off = np.sqrt(1 - corr.share) * off + np.sqrt(corr.share) * smooth
        return cls(p, off, gain)

    def read(self, T, rng):
        """Readings (K) for true temperatures T (..., n_sensors), absolute."""
        T = np.asarray(T, float)
        y = T + self.offset + self.gain * (T - T_TRIM) + rng.normal(0.0, self.profile.noise_K, T.shape)
        step = self.profile.step_K
        return np.round(y / step) * step if step > 0 else y


def sample(t_s, T, period_s, t0_s=0.0):
    """Zero-order hold of a field T (n, ...) sampled every `period` from t0."""
    t_s, T = np.asarray(t_s, float), np.asarray(T, float)
    if period_s <= 0 or len(T) != len(t_s) or np.any(np.diff(t_s) < 0):
        raise ValueError("need period_s > 0, one row of T per time, and sorted times")
    tol = max(1e-9 * period_s, 64 * np.finfo(float).eps * max(np.abs(t_s).max(initial=0.0), abs(t0_s)))
    k = np.floor((t_s - t0_s + tol) / period_s)                      # the last sample instant at or before t
    instant = t0_s + k * period_s
    first = np.searchsorted(t_s, instant - tol)                      # the step that took that sample
    out = T[np.clip(first, 0, len(t_s) - 1)].copy()
    out[(k < 0) | (instant < t_s[0] - tol)] = np.nan
    return out
