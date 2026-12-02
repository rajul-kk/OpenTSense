"""Tests for G109 amendment Parts A (cva6 unseen-design) and D7 (g71 swapped-stack)."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from gates.g84 import make_cases as mc
from gates.g109 import amend_cases as ac
from opentsense import manifest
from opentsense.bench.cases import CaseSet

PROGS = [f"p{i:02d}" for i in range(19)] + ["idle"]
PIN = {"train": PROGS[:11] + ["idle"], "cal": PROGS[11:15], "test": PROGS[15:19]}


def _fake_ctx():
    """Minimal g71-shaped context with identity thermal operator for fast unit tests."""
    nx = ny = 60
    dies = ["top", "bot"]
    act = np.zeros((ny, nx), bool)
    act[20:40, 20:40] = True
    dark = np.where(act, 0.0, 0.4 / (~act).sum())
    R = np.zeros((200, 2, ny, nx))
    sens = np.array([(d, r * 15, c * 15) for d in range(2) for r in range(2) for c in range(4)], dtype=int)
    tpu = {w: np.full((20, 20), v) for w, v in (("W1", 1.0), ("W2", 0.9), ("W3", 0.65))}
    tpu_rel = {w: float(tpu[w].sum() / tpu["W1"].sum()) for w in tpu}

    def solve(powers):
        return np.array([[p[d] for d in dies] for p in powers], dtype=np.float64)

    stack = SimpleNamespace(grid=(nx, ny), size_um=(3000.0, 3000.0), name="g71_3d")
    return {
        "stack": stack, "dies": dies, "solve": solve, "R": R, "sens": sens,
        "plumb": {"top": 0.0, "bot": 0.0}, "box": (20, 40, 20, 40, 20), "dark": dark,
        "tpu": tpu, "tpu_rel": tpu_rel,
    }


def test_cva6_all_test_unseen_design_and_ff_corner(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "SEGS", 3)
    maps = {k: np.full((32, 32), 0.086 / 1024) for k in ac.CVA6_KERNELS}
    totals = {k: 0.086 for k in ac.CVA6_KERNELS}
    rel = dict.fromkeys(ac.CVA6_KERNELS, 1e-5)
    out = tmp_path / "cva6.npz"
    info = ac.build_cva6(out, _fake_ctx(), maps, totals, rel, {})
    cs = CaseSet.load(out)
    assert cs.N == 9 and info["corner"] == "FF"
    assert (cs.split == "test").all() and (cs.tag == "unseen-design").all()
    assert set(cs.group.tolist()) == {f"cva6_{k}" for k in ac.CVA6_KERNELS}
    assert cs.P[:, 0].sum(1).mean() > 4.0 and cs.P[:, 1].sum(1).mean() < 2.0


def test_swapped_puts_cpu_on_top_and_tpu_on_buried_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "SEGS", 2)
    cpu_dir = tmp_path / "cpu"
    cpu_dir.mkdir()
    (cpu_dir / "result.json").write_text(
        json.dumps({"programs": {p: {"dyn_W": {"mean": 0.006}} for p in PROGS}}), encoding="utf-8"
    )
    rows = np.column_stack([np.arange(4), np.full((4, 16), 2.0)])
    for p in PROGS:
        (cpu_dir / p).mkdir()
        np.savetxt(cpu_dir / p / "timeline.csv", rows, delimiter=",")
    pin_path = tmp_path / "pin.json"
    pin_path.write_text(json.dumps({"programs_by_split": PIN}), encoding="utf-8")
    monkeypatch.setattr(mc, "G84_SPLIT_SHA", manifest.file_sha256(pin_path))

    spec = mc.CaseSpec("v2", str(cpu_dir), "tpu.npz", mc.TPU_WORKLOADS, str(pin_path))
    out = tmp_path / "g71_swapped.npz"
    info = ac.build_swapped(out, _fake_ctx(), spec, {})
    cs = CaseSet.load(out)
    assert info["swapped_dies"] and cs.N == 40
    assert info["normalisation_programs"] == sorted(PIN["train"])
    assert cs.P[:, 0].sum(1).mean() < 2.0 and cs.P[:, 1].sum(1).mean() > 4.0


def test_load_cva6_maps_refuses_total_mismatch(tmp_path, monkeypatch):
    fake_res = tmp_path / "result.json"
    fake_res.write_text(json.dumps({"cva6": {"totals_W": {"k0": 1.0, "k1": 1.0, "k2": 1.0}}}), encoding="utf-8")
    monkeypatch.setattr(ac, "G75_RESULT", fake_res)
    monkeypatch.setattr(ac.pmaps, "read_locations", lambda _: ((0, 0, 1, 1), {}))
    monkeypatch.setattr(ac.pmaps, "read_power", lambda _: ({}, 0.5))
    monkeypatch.setattr(ac.pmaps, "tile_map", lambda *_: (np.full((32, 32), 0.5 / 1024), 0))
    with pytest.raises(ValueError, match="differs from G75 record"):
        ac.load_cva6_maps(lambda p: p)
