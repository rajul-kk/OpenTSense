"""A case set read by other sensors: new sites, a sensor profile, one chip."""
import os

import numpy as np

from ..estimate import sensor, sensor_circuit
from ..stack import model
from .cases import CaseSet

STACKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "configs", "stacks")


def with_sites(cs, sensors):
    s = np.asarray(sensors, int)
    return CaseSet({**cs.a, "sensors": s, "readings": np.full((cs.N, len(s)), np.nan), "noise_K": np.nan})


def ambient_K(cs):
    return model.load(os.path.join(STACKS, f"{cs.stack_id}.yaml")).ambient_K


def _site_T(cs, s, ambient):
    """(N, m) absolute temperature (K) at sites s (m, 3) = (die, row, col) in every case."""
    return cs.T[:, s[:, 0], s[:, 1], s[:, 2]].astype(np.float64) + ambient


def read_chip(cs, profile, chip_seed, salt=102, corr=None):
    p = sensor.PROFILES[profile]
    rng = sensor.chip_rng(profile, chip_seed, salt)
    s = cs.sensors
    c = None if corr is None else sensor.Correlation((s[:, [2, 1]] + 0.5) * float(cs.cell_um) / 1000, s[:, 0], *corr)
    chip = sensor.Chip.draw(p, len(s), rng, c)
    ambient = ambient_K(cs)
    T = _site_T(cs, s, ambient)
    out = CaseSet({**cs.a, "readings": chip.read(T, rng) - ambient, "noise_K": p.total_sigma(T[cs.idx("train")])})
    return out, chip


def read_circuit(cs, name, profile, chip_seed, salt, squeeze_mV=None):
    """The case set read by one chip of a sensor_circuit.CircuitProfile at a corner."""
    rng = sensor.chip_rng(name, chip_seed, salt)
    corner = sensor_circuit.draw_corner(rng)
    s, ambient, tr = cs.sensors, ambient_K(cs), cs.idx("train")
    T = _site_T(cs, s, ambient)
    sq = None if squeeze_mV is None else np.asarray(squeeze_mV, float)
    if sq is not None and sq.shape != T.shape:
        raise ValueError(f"squeeze_mV is {sq.shape}, need one value per case and sensor {T.shape}")
    y = sensor_circuit.read(profile, corner, T, rng, sq) - ambient
    noise = profile.total_sigma(T[tr], None if sq is None else sq[tr])
    return CaseSet({**cs.a, "readings": y, "noise_K": noise}), corner


def with_sensor(cs, profile, chip_seed, salt=102, corr=None):
    return read_chip(cs, profile, chip_seed, salt, corr)[0]


def subset(cs, cols, profile):
    """The case set read by only the sensors `cols` of an already read chip."""
    cols = np.asarray(cols, int)
    s = cs.sensors[cols]
    T = _site_T(cs, s, ambient_K(cs))
    return CaseSet({**cs.a, "sensors": s, "readings": cs.readings[:, cols],
                    "noise_K": sensor.PROFILES[profile].total_sigma(T[cs.idx("train")])})
