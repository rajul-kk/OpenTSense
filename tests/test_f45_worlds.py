from gates.f45 import worlds


def test_htc_scale_only_changes_the_sink():
    base, k0 = worlds.world_stack(5.0, 1.0)
    hot, k1 = worlds.world_stack(5.0, 1.4)
    assert k0 == k1 and hot.htc == base.htc * 1.4 and hot.layers == base.layers


def test_htc1_grid_worlds_reuse_f44_and_held_out_are_off_grid():
    assert worlds.f44_dir("r5_h1") == "r5" and worlds.f44_dir("r5_h0.7") is None
    assert worlds.case_path("r5_h1").replace("\\", "/").endswith("gates/f44/runs/cases/r5.npz")
    grid_r = {r for r, _ in worlds.GRID.values()}
    grid_h = set(worlds.HTC_GRID)
    assert all(r not in grid_r and h not in grid_h for r, h in worlds.HELD_OUT.values())
