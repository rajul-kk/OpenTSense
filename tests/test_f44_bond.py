"""F44 (G85) bond tiers: stack edit and DFS."""
import numpy as np

from gates.f44.capture_bond import TIERS, tier_stack
from gates.f44.dry_floor import dfs_per_die


def test_tier_stack_changes_only_the_bond():
    base, k0 = tier_stack(*TIERS["r13"])
    assert k0 == 1.5                                    # G71 bit for bit, so r13 can reproduce G109's sha
    for t, (r, um) in TIERS.items():
        st, k = tier_stack(r, um)
        bond = next(lay for lay in st.layers if lay.name == "bond")
        assert np.isclose(bond.thickness_um / k, r)      # R'' = t / k in mm^2 K/W with t in um
        assert [lay for lay in st.layers if lay.name != "bond"] == [lay for lay in base.layers if lay.name != "bond"]
        assert {m: v for m, v in st.materials.items() if m != "bond"} == \
            {m: v for m, v in base.materials.items() if m != "bond"}, t


class _CS:
    def __init__(self, H_gain, noise, bot_gain=None, cross=0.0):
        rng = np.random.default_rng(0)
        self.dies = np.array(["top", "bot"])
        self.P = rng.normal(size=(50, 2, 4)).astype(np.float32)
        self.split = np.array(["train"] * 50)
        self.noise_K = noise
        R = np.zeros((8, 2, 1, 4))
        for j in range(8):                                # bin j (die-major) seen by one sensor on its own die
            R[j, j // 4, 0, j % 4] = H_gain if j < 4 or bot_gain is None else bot_gain
            R[j, 1 - j // 4, 0, j % 4] = cross            # and leaking into the other die's sensor
        self.R = R
        self.sensors = np.array([(d, 0, c) for d in range(2) for c in range(4)])

    def idx(self, s):
        return np.flatnonzero(self.split == s)


def test_dfs_per_die_bounds():
    hi = dfs_per_die(_CS(10.0, 0.01))                    # clean, well observed: DFS -> bins per die
    lo = dfs_per_die(_CS(1e-4, 1.0))                     # buried in noise: DFS -> 0
    assert all(3.9 < v <= 4.0 for v in hi.values())
    assert all(v < 1e-3 for v in lo.values())


def test_dfs_per_die_keeps_die_order_under_coupling():
    d = dfs_per_die(_CS(10.0, 0.1, bot_gain=0.05, cross=0.5))   # top well seen, bot weak and mixed into top
    assert d["top"] > 3.5 and d["bot"] < d["top"] - 1.0
