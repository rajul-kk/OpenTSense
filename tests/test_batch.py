"""Batch scoring (bench.batch) agrees with the single-set scorer on the same cases."""
import csv

import numpy as np
import pytest
from test_bench import synthetic

from opentsense.bench import batch, report
from opentsense.bench.cases import CaseSet


def test_batch_equals_score_on_the_same_rows(tmp_path):
    cs = synthetic()
    tier = CaseSet({**cs.a})
    tier.save(tmp_path / "tier.npz")
    cs.save(tmp_path / "train.npz")
    assert batch.main([str(tmp_path / "train.npz"), str(tmp_path / "tier.npz"), "--out", str(tmp_path / "o"),
                       "--estimators", "average,ridge_map"]) is None
    table = list(csv.reader(open(tmp_path / "o" / "table.csv")))
    assert tuple(table[0]) == batch.COLUMNS
    got = {(r[1], r[2], r[3], r[4]): float(r[5]) for r in table[1:] if r[5]}
    ref, _ = report.score(cs, ["average", "ridge_map"], n_boot=10)
    for n in ("average", "ridge_map"):
        for k in ("peak_err_K", "max_err_K", "peak_rel"):
            want = ref["estimators"][n]["summary"]["bot"]["unseen-workload"][k]["mean_group_median"]
            assert got[("unseen-workload", "bot", n, k)] == pytest.approx(want, rel=1e-12)


def test_batch_refuses_another_layout():
    cs = synthetic()
    other = CaseSet({**cs.a, "sensors": np.roll(cs.sensors, 1, axis=0)})
    with pytest.raises(ValueError, match="differ"):
        batch.batch(cs, {"x": other}, ["average"])


def test_batch_names_a_file_without_the_split():
    cs = synthetic()
    with pytest.raises(ValueError, match="x: no 'held'"):
        batch.batch(cs, {"x": cs}, ["average"], split="held")


def test_batch_refuses_a_file_given_twice(tmp_path):
    synthetic().save(tmp_path / "c.npz")
    p = str(tmp_path / "c.npz")
    with pytest.raises(SystemExit, match="twice"):
        batch.main([p, p, p, "--out", str(tmp_path / "o")])


def test_batch_refuses_another_cell_size_or_power_bins():
    cs = synthetic()
    with pytest.raises(ValueError, match="differ"):
        batch.batch(cs, {"x": CaseSet({**cs.a, "cell_um": 2 * float(cs.cell_um)})}, ["average"])
    with pytest.raises(ValueError, match="differ"):
        no_R = {k: v for k, v in cs.a.items() if k != "R"}
        batch.batch(CaseSet(no_R), {"x": CaseSet({**no_R, "P": cs.P[:, :, :1]})}, ["average"])


def test_batch_refuses_test_groups_seen_in_training_unless_asked():
    cs = synthetic()
    leak = CaseSet({**cs.a, "split": np.where(cs.split == "train", "test", "train")})
    with pytest.raises(ValueError, match="x: .* training groups"):
        batch.batch(cs, {"x": leak}, ["average"])
    rows = batch.batch(cs, {"x": leak}, ["average"], seen_groups=True)
    seen = len(set(cs.group[cs.idx("train")]))
    assert rows and {r[-1] for r in rows} == {seen}
    assert {r[-1] for r in batch.batch(cs, {"x": cs}, ["average"])} == {0}
    train_groups = np.unique(cs.group[cs.idx("train")])[:2]
    part = CaseSet({**cs.a, "split": np.where(np.isin(cs.group, train_groups), "test", cs.split)})
    with pytest.raises(ValueError, match="x: 2 'test' groups are training groups"):
        batch.batch(cs, {"x": part}, ["average"])
    assert {r[-1] for r in batch.batch(cs, {"x": part}, ["average"], seen_groups=True)} == {2}
