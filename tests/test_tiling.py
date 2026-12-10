"""Native-scale tiling (bench.tiling) against F54's gate code."""
import os

import numpy as np
import pytest

from opentsense.bench import tiling

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOWS = os.path.join(ROOT, "gates", "f54", "dry", "windows.npz")


def test_place_cores_keeps_power_and_stays_in_the_block():
    maps = {"p": np.random.default_rng(0).random((5, 4, 4)), "idle": np.full((3, 4, 4), 0.01)}
    M = tiling.place_cores(["p"], maps, segs=2, n_core=3, pitch_um=30.0, cell_um=10.0, origin=(2, 1),
                           shape=(16, 16), idle_share=0.3, seed=1)
    assert M.shape == (2, 16, 16)
    assert not M[:, :2].any() and not M[:, :, :1].any() and not M[:, 11:].any() and not M[:, :, 10:].any()
    rng = np.random.default_rng(1)
    off, idle = rng.integers(0, 10 ** 6, 9), rng.random(9) < 0.3
    want = sum((maps["idle"] if idle[j] else maps["p"])[off[j] % (3 if idle[j] else 5)].sum() for j in range(9))
    assert M[0].sum() == pytest.approx(want)


TPU = os.path.join(ROOT, "gates", "g100", "runs", "tpu-800", "maps.npz")


@pytest.mark.skipif(not os.path.exists(TPU), reason="G100's TPU maps not present")
def test_tpu_tiles_at_native_scale():
    z = np.load(TPU)
    maps = {w: z[w][None] for w in ("W1", "W2", "W3")}      # one map per workload: a one-window program
    pitch = float(z["die_um"][2])                             # 97.448 um TPU die (G99)
    M = tiling.place_cores(["W1"], maps, segs=1, n_core=10, pitch_um=pitch, cell_um=50.0, origin=(20, 20),
                           shape=(60, 60), idle_share=0.0, seed=0, idle="W3")
    assert M[0].sum() == pytest.approx(100 * z["W1"].sum())  # about 1.97 W, against G71's stretched 6.94 W
    assert M[0, 20:40, 20:40].sum() == pytest.approx(M[0].sum())


@pytest.mark.skipif(not os.path.exists(WINDOWS), reason="F54's windows.npz not present")
@pytest.mark.parametrize("arm", ["instance", "uniform"])
def test_matches_f54_bitwise(arm):
    from gates.f54.dry import floorplan as fp
    W = np.load(WINDOWS)
    progs, cell_um, origin, shape = ["aha-mont64", "crc32"], 50.0, (20, 20), (60, 60)
    want = fp.floorplan_blocks(progs, fp.core_maps(W, arm), cell_um, *origin, *shape)
    maps = tiling.core_maps(W["keys"], W["dyn"], W["leak"], fp.CLOCK, arm)
    got = tiling.place_cores(progs, maps, fp.make_cases.SEGS, fp.NCORE, fp.PITCH_UM, cell_um, origin, shape,
                             fp.IDLE_SHARE, fp.SEED)
    assert got.tobytes() == want.tobytes()
