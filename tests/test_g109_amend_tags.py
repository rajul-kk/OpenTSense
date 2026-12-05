"""Tests for G109 amendment Part E (amend_tags.py): tag check and index entries."""
from types import SimpleNamespace

import numpy as np
import pytest

from gates.g109 import amend_tags as at


def _cs(tags, splits, groups):
    return SimpleNamespace(tag=np.array(tags), split=np.array(splits), group=np.array(groups),
                           stack_id=np.array("g71_3d"), sha256=lambda: "abc")


def test_check_tag_passes_when_every_test_case_carries_the_tag():
    at.check_tag("x", _cs(["seen-group", "unseen-workload"], ["train", "test"], ["a", "b"]), "unseen-workload")


def test_check_tag_refuses_a_mixed_or_wrong_test_tag():
    with pytest.raises(SystemExit, match="expected unseen-workload"):
        at.check_tag("x", _cs(["unseen-workload", "unseen-hotspot"], ["test", "test"], ["a", "b"]), "unseen-workload")


def test_entry_counts_only_masked_cases_and_sorts_groups():
    cs = _cs(["t"] * 4, ["train", "test", "test", "test"], ["z", "b", "a", "b"])
    e = at.entry(cs, cs.split == "test", "unseen-workload", "scored", "n")
    assert (e["cases"], e["groups"], e["stack"], e["sha256"]) == (3, ["a", "b"], "g71_3d", "abc")


def test_every_f46_set_is_registered_in_f46_tags():
    from gates.f46 import run as f46
    assert set(at.F46_TAGS) == set(f46.TAGS)
