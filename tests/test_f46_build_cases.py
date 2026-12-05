"""F46 case builder (gates/f46/build_cases.py): the hotspot generator and the dynamic-power reader."""
from types import SimpleNamespace

import numpy as np
import pytest

from gates.f46 import build_cases as bc
from gates.g84 import make_cases as mc

BLOCK = (20, 40, 20, 40)


def ctx():
    return {"box": (*BLOCK, 20), "dark": np.full((60, 60), 0.001), "stack": SimpleNamespace(grid=(60, 60)),
            "tpu_rel": {"W1": 1.0, "W2": 0.8, "W3": 1.2}}


@pytest.mark.parametrize("side", [bc.BOT_SIDE, bc.TOP_SIDE])
def test_rect_inside_block_with_drawn_sides(side):
    rng = np.random.default_rng(0)
    for centre in [(20.5, 20.5), (39.5, 39.5), (30, 30)]:
        for _ in range(50):
            rs, cs = bc.rect(rng, side, centre, BLOCK)
            assert BLOCK[0] <= rs.start < rs.stop <= BLOCK[1] and BLOCK[2] <= cs.start < cs.stop <= BLOCK[3]
            assert side[0] <= rs.stop - rs.start <= side[1] and side[0] <= cs.stop - cs.start <= side[1]


def test_concentrated_puts_three_quarters_on_the_rectangle():
    c = ctx()
    rs, cs = slice(22, 27), slice(25, 31)
    m = bc.concentrated(c, rs, cs, 2.0)
    added = m - c["dark"]
    assert np.isclose(added.sum(), 2.0)
    assert np.isclose(added[rs, cs].sum(), 1.5)
    outside = np.ones((60, 60), bool)
    outside[20:40, 20:40] = False
    assert np.all(added[outside] == 0)


def test_hotspot_generator_shape_groups_and_power():
    c = ctx()
    powers, P_bins, meta = bc.hotspot_powers(c, np.random.default_rng(bc.SEEDS["hotspot"]))
    assert len(powers) == 160 and np.array(P_bins).shape == (160, 2, mc.NBIN * mc.NBIN)
    groups = [m[0] for m in meta]
    assert sorted(set(groups)) == [f"hot_z{z}" for z in range(8)] and all(groups.count(g) == 20 for g in set(groups))
    for p, (g, _) in zip(powers, meta, strict=True):
        cpu = (p["bot"] - c["dark"]).sum()
        assert 0.9 * mc.CPU_BLOCK_W - 1e-9 <= cpu <= 1.1 * mc.CPU_BLOCK_W + 1e-9
        zr, zc = bc.ZONES[int(g[-1])]
        hot = p["bot"] - c["dark"]
        r, col = np.unravel_index(np.argmax(hot), hot.shape)   # the hot rectangle overlaps the group's zone centre
        zone_r = 20 + zr * bc.ZONE_H + bc.ZONE_H / 2
        zone_c = 20 + zc * bc.ZONE_W + bc.ZONE_W / 2
        assert abs(r + 0.5 - zone_r) <= 4 + 1 and abs(col + 0.5 - zone_c) <= 4 + 1


def test_hotspot_generator_is_seeded():
    a = bc.hotspot_powers(ctx(), np.random.default_rng(1))[0]
    b = bc.hotspot_powers(ctx(), np.random.default_rng(1))[0]
    assert all(np.array_equal(x["bot"], y["bot"]) and np.array_equal(x["top"], y["top"]) for x, y in zip(a, b, strict=True))


def write_run(tmp_path, ann=(990, 10), totals=((1e-3, 2e-3), (3e-3, 4e-3))):
    run = tmp_path / "run"
    (run / "windows").mkdir(parents=True)
    (run / "windows" / "p.txt").write_text("\n".join(str(100 * (i + 1)) for i in range(len(totals))) + "\n")
    (run / "p" / "power").mkdir(parents=True)
    for i, (a, b) in enumerate(totals):
        (run / "p" / "power" / f"w{i:03d}.txt").write_text(
            f"Annotated {ann[0]} pin activities.\nunannotated {ann[1]}\nTotal {a:.6e} {b:.6e} 1.0e-04 {a + b + 1e-4:.6e} 100%\n")
    return run


def test_dyn_mean_is_internal_plus_switching(tmp_path):
    assert np.isclose(bc.dyn_mean(write_run(tmp_path), "p"), np.mean([3e-3, 7e-3]))


def test_dyn_mean_refuses_low_annotation(tmp_path):
    with pytest.raises(ValueError, match="annotation"):
        bc.dyn_mean(write_run(tmp_path, ann=(900, 100)), "p")


def test_hotspot_top_die_holds_three_quarters_on_its_rectangle_in_the_tpu_envelope():
    c = ctx()
    powers, _, meta = bc.hotspot_powers(c, np.random.default_rng(bc.SEEDS["hotspot"]))
    for p, (_, w) in zip(powers, meta, strict=True):
        added = p["top"] - c["dark"]
        total = added.sum()
        assert 0.9 * mc.TPU_BLOCK_W * c["tpu_rel"][w] - 1e-9 <= total <= 1.1 * mc.TPU_BLOCK_W * c["tpu_rel"][w] + 1e-9
        hot = np.isclose(added, added.max())
        assert np.isclose(added[hot].sum() / total, bc.HOT_SHARE)
        assert np.all(added[:20, :] == 0) and np.all(added[40:, :] == 0)


def test_design_powers_scale_each_kernel_by_its_total_over_the_normaliser():
    c = ctx()
    c["tpu"] = {w: np.ones((20, 20)) for w in mc.TPU_WORKLOADS}
    maps = {"k0": np.full((32, 32), 2.0 / 1024), "k1": np.full((32, 32), 1.0 / 1024)}
    powers, _, meta = bc.design_powers(c, "ihp", maps, 1.5, np.random.default_rng(0))
    assert len(powers) == 2 * mc.SEGS and sorted({m[0] for m in meta}) == ["ihp_k0", "ihp_k1"]
    for p, (g, _) in zip(powers, meta, strict=True):
        scale = mc.CPU_BLOCK_W * maps[g[4:]].sum() / 1.5
        assert 0.9 * scale - 1e-9 <= (p["bot"] - c["dark"]).sum() <= 1.1 * scale + 1e-9


def test_dyn_mean_refuses_an_empty_window_list(tmp_path):
    run = write_run(tmp_path)
    (run / "windows" / "p.txt").write_text("")
    with pytest.raises(ValueError, match="no windows"):
        bc.dyn_mean(run, "p")


def test_dyn_mean_hashes_every_file_it_reads(tmp_path):
    seen = []
    bc.dyn_mean(write_run(tmp_path), "p", lambda f: seen.append(f) or f)
    assert [f.replace("\\", "/").split("run/")[1] for f in seen] == ["windows/p.txt", "p/power/w000.txt",
                                                                        "p/power/w001.txt"]
