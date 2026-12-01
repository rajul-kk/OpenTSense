"""G109 case builder: the pinned split resolves exactly and normalises on train only (L23, bar 2)."""

import json

import numpy as np
import pytest
import scipy.sparse as sp

from gates.g84 import make_cases as mc
from gates.g93 import stacks
from opentsense import manifest
from opentsense.bench.cases import CaseSet

PROGS = [f"p{i:02d}" for i in range(19)] + ["idle"]
PIN = {"train": PROGS[:11] + ["idle"], "cal": PROGS[11:15], "test": PROGS[15:19]}


def _spec(tmp_path, monkeypatch, pin):
    path = tmp_path / "pin.json"
    path.write_text(json.dumps({"programs_by_split": pin}), encoding="utf-8")
    monkeypatch.setattr(mc, "G84_SPLIT_SHA", manifest.file_sha256(path))
    return mc.CaseSpec("v2", "cpu", "tpu.npz", mc.TPU_WORKLOADS, split_pin_path=str(path))


def test_pinned_split_normalises_on_train_only(tmp_path, monkeypatch):
    split_of, norm = mc.resolve_split_and_norm(PROGS, _spec(tmp_path, monkeypatch, PIN), np.random.default_rng(0))
    assert {s: sorted(p for p in PROGS if split_of[p] == s) for s in mc.SPLITS} == {s: sorted(v) for s, v in PIN.items()}
    assert norm == sorted(PIN["train"])


def test_program_in_two_splits_is_refused(tmp_path, monkeypatch):
    spec = _spec(tmp_path, monkeypatch, PIN | {"cal": [*PIN["cal"], "p00"]})
    with pytest.raises(ValueError, match="exactly once"):
        mc.resolve_split_and_norm(PROGS, spec, np.random.default_rng(0))


def test_changed_pin_file_is_refused(tmp_path, monkeypatch):
    spec = _spec(tmp_path, monkeypatch, PIN)
    monkeypatch.setattr(mc, "G84_SPLIT_SHA", "0" * 64)
    with pytest.raises(ValueError, match="not G84's pinned split"):
        mc.resolve_split_and_norm(PROGS, spec, np.random.default_rng(0))


def test_v1_split_is_seeded_over_all_programs():
    split_of, norm = mc.resolve_split_and_norm(PROGS, mc.spec_v1(), np.random.default_rng(84))
    assert norm == PROGS and split_of["idle"] == "train"
    assert [sum(v == s for v in split_of.values()) for s in mc.SPLITS] == [12, 4, 4]


@pytest.mark.parametrize("src_shape,dst_shape", [((4, 4), (22, 22)), ((4, 4), (15, 21)), ((32, 32), (15, 21))])
def test_resample_rectangular_conserves_total_and_layout(src_shape, dst_shape):
    M = np.arange(1, np.prod(src_shape) + 1, dtype=float).reshape(src_shape)
    out = mc.resample(M, *dst_shape)
    assert out.shape == dst_shape and np.isclose(out.sum(), M.sum(), rtol=1e-12) and (out > 0).all()
    assert out[0, 0] < out[0, -1] < out[-1, -1]          # the ramp keeps its direction


@pytest.mark.parametrize("grid,box", [((30, 30), (4, 26, 4, 26)), ((59, 61), (22, 37, 20, 41))])
def test_bin_slices_tile_the_powered_box_once(grid, box):
    i0, i1, j0, j1 = box
    mask = np.zeros(grid, int)
    for r, c in mc.bin_slices(*box):
        mask[r, c] += 1
    assert len(mc.bin_slices(*box)) == 100 and (mask[i0:i1, j0:j1] == 1).all() and mask.sum() == (i1 - i0) * (j1 - j0)


@pytest.mark.parametrize("stack_name", ["s2", "s4"])
def test_s_stack_builder_with_synthetic_operator(tmp_path, monkeypatch, stack_name):
    st, P_nom = stacks.build(stack_name, 500.0)
    nx, ny = st.grid
    j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
    op_dir = tmp_path / f"op-{stack_name}"
    op_dir.mkdir()
    src = {d.name: i for i, d in enumerate(st.dies)}
    sp.save_npz(op_dir / "pact.A.npz", sp.eye(len(st.dies) * nx * ny, format="csc"))
    (op_dir / "meta.json").write_text(json.dumps({"src": src, "cell_um": 500.0}), encoding="utf-8")
    np.savez_compressed(op_dir / "ref.npz", **{d.name: P_nom[d.name] for d in st.dies})

    cpu_dir = tmp_path / "cpu"
    cpu_dir.mkdir()
    (cpu_dir / "result.json").write_text(
        json.dumps({"programs": {p: {"dyn_W": {"mean": 0.01 + 0.001 * i}} for i, p in enumerate(PROGS)}}),
        encoding="utf-8",
    )
    rows = np.column_stack([np.arange(4), np.full((4, 16), 2.0)])
    for p in PROGS:
        (cpu_dir / p).mkdir()
        np.savetxt(cpu_dir / p / "timeline.csv", rows, delimiter=",")
    tpu_path = tmp_path / "tpu.npz"
    np.savez(tpu_path, W1=np.ones((32, 32)), W2=np.full((32, 32), 0.9), W3=np.full((32, 32), 0.6))
    pin_path = tmp_path / "pin.json"
    pin_path.write_text(json.dumps({"programs_by_split": PIN}), encoding="utf-8")
    monkeypatch.setattr(mc, "G84_SPLIT_SHA", manifest.file_sha256(pin_path))
    monkeypatch.setattr(mc, "SEGS", 2)

    spec = mc.CaseSpec("v2", str(cpu_dir), str(tpu_path), mc.TPU_WORKLOADS, str(pin_path), stack=stack_name, op_dir=str(op_dir))
    out = tmp_path / f"{stack_name}.npz"
    info = mc.main(str(out), spec)
    cs = CaseSet.load(str(out))
    assert cs.N == 40 and max(info["plumbing_max_dT_K"].values()) < 1e-12
    assert cs.T.shape[2:] == (i1 - i0, j1 - j0)   # cropped to powered silicon; sensors are die-local
    assert ((cs.sensors[:, 1] >= 0) & (cs.sensors[:, 1] < i1 - i0)).all()
    assert ((cs.sensors[:, 2] >= 0) & (cs.sensors[:, 2] < j1 - j0)).all()
    if stack_name == "s4":
        assert (cs.tag == "unseen-stack").all() and (cs.split == "test").all()
        assert info["normalisation_programs"] == sorted(PIN["train"])
    else:
        assert set(cs.tag.tolist()) == {"seen-group", "unseen-workload"} and str(cs.dies[-1]) == "base"
        assert np.allclose(cs.P[:, :-1].sum(2), 1.5, rtol=0.16)


def test_check_flags_each_wrong_input_or_population():
    from types import SimpleNamespace

    from gates.g109 import check

    with open(mc.G84_SPLIT, encoding="utf-8") as fh:
        pin = {s: sorted(v) for s, v in json.load(fh)["programs_by_split"].items()}
    inv = ["gates/g84/dry/cases.json", "gates/g109/record/ibex-tt/result.json", "gates/g100/record/tpu-800/maps.npz"]
    good = {"inputs_sha256": {p: manifest.file_sha256(mc.os.path.join(mc.ROOT, p)) for p in inv}, "sha256": "x",
            "programs_by_split": pin, "normalisation_programs": pin["train"], "plumbing_max_dT_K": {"top": 0.0},
            "spec": {"stack": "s4"}}

    def cs(split, group="crc32", sha="x"):
        return SimpleNamespace(split=np.array([split] * 2), tag=np.array(["unseen-stack"] * 2),
                               group=np.array([group] * 2), sha256=lambda: sha)

    assert all(check.check(good, cs("test")).values())
    old_cpu = {k: v for k, v in good["inputs_sha256"].items() if "ibex-tt" not in k} | {
        "gates/g81b/record/result.json": manifest.file_sha256(mc.os.path.join(mc.ROOT, "gates/g81b/record/result.json"))}
    g71 = good | {"spec": {"stack": "g71"}}
    wrong = [("1_inputs_are_the_inventory", good | {"inputs_sha256": old_cpu}, cs("test")),
             ("2_split_pinned_train_norm", good | {"normalisation_programs": pin["train"] + pin["test"]}, cs("test")),
             ("2_split_pinned_train_norm", good, cs("train")),                     # S4 case in train
             ("2_split_pinned_train_norm", good, cs("test", sha="y")),             # npz is not the manifest's
             ("2_split_pinned_train_norm", g71, cs("train", pin["test"][0]))]      # G84 test program in train
    for bar, info, c in wrong:
        r = check.check(info, c)
        assert not r[bar] and all(v for k, v in r.items() if k != bar), (bar, r)
    assert all(check.check(g71, cs("train", pin["train"][0])).values())
