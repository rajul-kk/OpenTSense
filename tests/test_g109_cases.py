"""G109 case builder: the pinned split resolves exactly and normalises on train only (L23, bar 2)."""

import json

import numpy as np
import pytest

from gates.g84 import make_cases as mc
from opentsense import manifest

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
