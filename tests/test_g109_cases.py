"""Synthetic unit tests for G109 v2 case-builder spec plumbing and L23 / bar-2 guards (no thermal solve)."""

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from gates.g84 import make_cases as mc
from opentsense.bench.cases import CaseSet


def _synthetic_env(tmp_path):
    """Build synthetic G81b-format CPU run, TPU maps, pinned split JSON, and 60x60 active mask."""
    progs = [f"p{i:02d}" for i in range(19)] + ["idle"]
    train = progs[:11] + ["idle"]
    cal = progs[11:15]
    test = progs[15:19]

    cpu_dir = tmp_path / "cpu_run"
    cpu_dir.mkdir()
    programs_doc = {}
    rng = np.random.default_rng(109)
    for idx, p in enumerate(progs):
        # Give test/cal much larger mean power than train so train-only vs all-program median differs sharply.
        mean_w = 0.005 if p in train else 0.050
        programs_doc[p] = {"dyn_W": {"mean": mean_w + 1e-4 * idx}}
        p_dir = cpu_dir / p
        p_dir.mkdir()
        rows = np.column_stack([np.arange(1, 41) * 1000, rng.integers(1, 50, size=(40, 16))])
        np.savetxt(p_dir / "timeline.csv", rows, delimiter=",", fmt="%d")
    (cpu_dir / "result.json").write_text(json.dumps({"programs": programs_doc}), encoding="utf-8", newline="\n")

    tpu_path = tmp_path / "tpu_maps.npz"
    np.savez(
        tpu_path,
        W1=np.full((32, 32), 2.0e-5),
        W2=np.full((32, 32), 1.8e-5),
        W3=np.full((32, 32), 1.5e-5),
    )

    pin_path = tmp_path / "split_pin.json"
    pin_path.write_text(
        json.dumps({"programs_by_split": {"train": train, "cal": cal, "test": test}}),
        encoding="utf-8",
        newline="\n",
    )

    g71_dir = tmp_path / "g71"
    (g71_dir / "inputs").mkdir(parents=True)
    act = np.zeros((60, 60), dtype=bool)
    act[20:40, 20:40] = True
    np.savez(g71_dir / "inputs/maps.npz", act3=act)

    def fake_solver():
        stack = SimpleNamespace(grid=(60, 60), size_um=(3000.0, 3000.0))
        dies = ["top", "bot"]

        def solve(powers):
            out = np.empty((len(powers), 2, 60, 60), dtype=np.float64)
            for j, pmap in enumerate(powers):
                out[j, 0] = 10.0 * pmap["top"] + 2.0 * pmap["bot"]
                out[j, 1] = 2.0 * pmap["top"] + 12.0 * pmap["bot"]
            return out

        return stack, dies, solve

    return progs, train, cal, test, cpu_dir, tpu_path, pin_path, g71_dir, fake_solver


def test_v2_spec_plumbing_train_only_norm_and_a2_hashes(tmp_path):
    _, train, cal, test, cpu_dir, tpu_path, pin_path, g71_dir, fake_solver = _synthetic_env(tmp_path)
    pin_sha = mc._file_sha256(pin_path)
    spec = mc.CaseSpec(
        name="v2",
        cpu_run_dir=str(cpu_dir),
        tpu_maps_path=str(tpu_path),
        tpu_keys=("W1", "W2", "W3"),
        split_mode="pinned",
        split_pin_path=str(pin_path),
        normalisation="train",
        split_pin_sha256=pin_sha,
    )
    out_npz = tmp_path / "v2_synth.npz"
    info = mc.main(str(out_npz), spec, solver_fn=fake_solver, g71_dir=str(g71_dir), check_plumbing=False)

    cs = CaseSet.load(out_npz)
    assert info["sha256"] == cs.sha256()
    assert info["programs_by_split"] == {"train": sorted(train), "cal": sorted(cal), "test": sorted(test)}
    assert info["normalisation_programs"] == sorted(train)
    assert set(info["normalisation_programs"]).isdisjoint(set(cal) | set(test))
    # Median must reflect train-only (~0.005), not the inflated cal/test values (~0.050).
    assert info["normalisation_median_W"] < 0.01
    assert info["spec"]["name"] == "v2"
    assert info["spec"]["tpu_keys"] == ["W1", "W2", "W3"]
    # A2: every input file (result.json, all 20 timelines, TPU maps, split pin, g71 maps, script) is hashed.
    assert len(info["inputs_sha256"]) == 20 + 5


def test_v2_refuses_leaked_norm_duplicate_split_and_bad_pin(tmp_path):
    progs, train, cal, test, cpu_dir, tpu_path, pin_path, _, _ = _synthetic_env(tmp_path)
    base = mc.CaseSpec(
        name="v2",
        cpu_run_dir=str(cpu_dir),
        tpu_maps_path=str(tpu_path),
        tpu_keys=("W1", "W2", "W3"),
        split_mode="pinned",
        split_pin_path=str(pin_path),
        normalisation="train",
    )
    # 1. Deliberately leaked normalisation ("all" under v2) must raise (bar 2 / L23).
    with pytest.raises(ValueError, match="train-only normalisation"):
        mc.resolve_split_and_norm(progs, replace(base, normalisation="all"), np.random.default_rng(1))

    # 2. Seeded split under v2 must raise.
    with pytest.raises(ValueError, match="pinned"):
        mc.resolve_split_and_norm(progs, replace(base, split_mode="seeded"), np.random.default_rng(1))

    # 3. A program listed in two splits must raise.
    dup_pin = tmp_path / "dup_pin.json"
    dup_pin.write_text(
        json.dumps({"programs_by_split": {"train": train, "cal": [*cal, train[0]], "test": test}}),
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(ValueError, match="multiple splits"):
        mc.resolve_split_and_norm(progs, replace(base, split_pin_path=str(dup_pin)), np.random.default_rng(1))

    # 4. Pin SHA-256 mismatch must raise.
    with pytest.raises(ValueError, match="pinned split sha256"):
        mc.resolve_split_and_norm(progs, replace(base, split_pin_sha256="0" * 64), np.random.default_rng(1))


def test_cli_flags_and_default_specs():
    a1 = mc.parse_args(["out.npz"])
    assert a1.out == "out.npz" and a1.v2 is False and a1.cpu_run is None
    a2 = mc.parse_args(["--v2", "out.npz", "--cpu-run", "/tmp/tt"])
    assert a2.out == "out.npz" and a2.v2 is True and a2.cpu_run == "/tmp/tt"
    with pytest.raises(SystemExit):
        mc.parse_args(["out.npz", "--cpu-run", "/tmp/tt"])
    s2 = mc.spec_v2()
    assert s2.tpu_keys == ("W1", "W2", "W3")
    assert s2.tpu_maps_path.replace("\\", "/").endswith("gates/g100/record/tpu-800/maps.npz")
    assert s2.cpu_run_dir.replace("\\", "/").endswith("gates/g81b/runs/main")
