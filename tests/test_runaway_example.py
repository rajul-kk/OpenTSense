"""The packaged runaway example reproduces G95's recorded margin for its shipped case."""
from importlib import resources

import numpy as np

from opentsense.examples import runaway_margin

G95_LVT_K0_F = 0.22205001439501956  # gates/g95/runs/main/asap7_lvt/sweep_asap7_lvt.json, windows.k0.f_nominal


def test_example_reproduces_g95_margin():
    with resources.as_file(resources.files("opentsense.data") / "g95_lvt_k0.npz") as p, np.load(p) as d:
        assert float(d["f_nominal"]) == G95_LVT_K0_F
    assert abs(runaway_margin.main() * G95_LVT_K0_F - 1) < 1e-4
