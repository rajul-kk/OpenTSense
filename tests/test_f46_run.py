"""F46's sealed runner (gates/f46/run.py): bars, verdict, controls and the FAIL record, each failing on its own."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from gates.f46 import run as f46

FLOORS = {"g71": {"cov_sd": 0.0065, "guard_sd": {0.01: 0.0048, 0.05: 0.0178}},
          "s2": {"cov_sd": 0.0373, "guard_sd": {0.01: 0.0154, 0.05: 0.0213}}}


def test_bar_arithmetic_and_floor():
    assert np.isclose(f46.bar(5, 0.0), 0.90 - np.sqrt(0.09 / 5))
    assert f46.bar(5, 0.0065) == 0.75 and f46.bar(5, 0.0373) == 0.75
    assert np.isclose(f46.bar(100, 0.0), 0.87)


def test_dry_floors_read_probe_v2():
    dry = json.loads((f46.ROOT / f46.DRY).read_text(encoding="utf-8"))
    fl = f46.dry_floors(dry)
    assert round(fl["g71"]["cov_sd"], 4) == 0.0065 and round(fl["s2"]["cov_sd"], 4) == 0.0373
    assert round(fl["g71"]["guard_sd"][0.05], 4) == 0.0178 and round(fl["s2"]["guard_sd"][0.01], 4) == 0.0154


def scores_with(cov=None, guard=None):
    """Every tag passing dwr_pool, failing ctrl_median and passing the guard; `guard` maps "tag/vN" to overrides."""
    cov, guard = cov or {}, guard or {}
    scores = {}
    for t in f46.TAGS:
        arms = {a: {"group_mean": 0.95} for a in f46.probe.ARMS}
        arms["ctrl_median"] = {"group_mean": 0.5}
        for a, v in cov.get(t, {}).items():
            arms[a] = {"group_mean": v}
        g = {"E_minus_R": 0.2, "E_minus_R_ci95": [0.1, 0.3], "viol_E": 0.01, "viol_R": 0.01}
        scores[t] = {"arms": arms, "guard": {k: dict(g, **guard.get(f"{t}/{k}", {})) for k in ("v1", "v5")}}
    return scores


def bar_of(tag):
    return f46.bar(f46.TAGS[tag][1], FLOORS[f46.TAGS[tag][0]]["cov_sd"])


def failing(b):
    """Every check that did not pass, as (kind, key)."""
    sec = b["secondary"]
    return ([("primary", k) for k, v in b["primary"].items() if not v]
            + [("control", k) for k, v in b["control"].items() if not v]
            + [("a", k) for k, v in sec["a"].items() if not v]
            + [("b", k) for k, v in sec["b"].items() if v is not True]
            + [("c", k) for k, v in sec["c"].items() if not v["pass"]])


def test_all_good_passes():
    b = f46.bars(scores_with(), FLOORS)
    assert b["verdict"] == "PASS" and failing(b) == []
    assert np.isclose(b["bar"]["g71_hotspot"], 0.90 - np.sqrt(0.09 / 8) - 3 * 0.0065)


@pytest.mark.parametrize("tag", f46.PRIMARY)
def test_each_primary_conjunct_fails_alone(tag):
    b = f46.bars(scores_with({tag: {"dwr_pool": 0.7499}}), FLOORS)
    assert b["verdict"] == "FAIL" and failing(b) == [("primary", tag)]


def test_primary_passes_at_the_bar():
    assert f46.bars(scores_with({t: {"dwr_pool": 0.75} for t in f46.PRIMARY}), FLOORS)["verdict"] == "PASS"


@pytest.mark.parametrize("tag", f46.PRIMARY)
def test_control_passing_on_a_workload_tag_is_inconclusive(tag):
    b = f46.bars(scores_with({tag: {"ctrl_median": bar_of(tag)}}), FLOORS)
    assert b["verdict"] == "INCONCLUSIVE" and failing(b) == [("control", tag)]


@pytest.mark.parametrize("tag", f46.SECONDARY_B)
def test_control_passing_on_a_secondary_b_tag_voids_only_that_check(tag):
    b = f46.bars(scores_with({tag: {"ctrl_median": bar_of(tag)}}), FLOORS)
    assert b["verdict"] == "PASS" and b["secondary"]["b"][tag] == "INCONCLUSIVE" and failing(b) == [("b", tag)]
    assert b["ctrl_median_fails"][tag] is False


def test_control_passing_on_cva6_is_reported_only():
    b = f46.bars(scores_with({"g71_cva6": {"ctrl_median": 0.99}}), FLOORS)
    assert b["verdict"] == "PASS" and failing(b) == [] and b["ctrl_median_fails"]["g71_cva6"] is False


@pytest.mark.parametrize("tag,arm", [(t, a) for t in f46.PRIMARY for a in ("dwr_gmax", "act_class")])
def test_each_secondary_a_check_fails_alone(tag, arm):
    b = f46.bars(scores_with({tag: {arm: 0.7499}}), FLOORS)
    assert b["verdict"] == "PASS" and failing(b) == [("a", f"{tag}/{arm}")]


@pytest.mark.parametrize("tag", f46.SECONDARY_B)
def test_each_secondary_b_check_fails_alone(tag):
    b = f46.bars(scores_with({tag: {"dwr_pool": bar_of(tag) - 1e-4}}), FLOORS)
    assert b["verdict"] == "PASS" and failing(b) == [("b", tag)] and b["secondary"]["b"][tag] is False


GUARD_FAILS = {"ci_lower_gt_0": lambda v: {"E_minus_R_ci95": [-0.1, 0.3]},
               "ge_3sd": lambda v: {"E_minus_R": 0.001, "E_minus_R_ci95": [0.0005, 0.3]},
               "viol_E_le_target": lambda v: {"viol_E": v + f46.GUARD_SLACK[v] + 1e-3,
                                              "viol_R": v + f46.GUARD_SLACK[v] + 1e-3},
               "viol_E_le_R": lambda v: {"viol_R": 0.0}}


@pytest.mark.parametrize("tag", f46.PRIMARY)
@pytest.mark.parametrize("v", f46.probe.TARGET_VIOLS)
@pytest.mark.parametrize("check", list(GUARD_FAILS))
def test_each_guard_conjunct_fails_alone(tag, v, check):
    key = f"{tag}/v{round(v * 100)}"
    b = f46.bars(scores_with(guard={key: GUARD_FAILS[check](v)}), FLOORS)
    assert b["verdict"] == "PASS" and failing(b) == [("c", key)]
    assert [k for k in GUARD_FAILS if not b["secondary"]["c"][key][k]] == [check]


def test_seed_aggregation_is_the_arithmetic_mean():
    per = [{"group_mean": m, "overall": m, "group_min": m, "half_width_K": m, "per_group": {"a": m}}
           for m in (0.7, 0.8, 1.0)]
    r = f46.mean_over_seeds(per)
    assert r["group_mean"] == pytest.approx(2.5 / 3) and r["per_group"]["a"] == pytest.approx(2.5 / 3)
    assert r["per_seed"]["group_mean"] == [0.7, 0.8, 1.0]


def test_train_context_excludes_test_rows():
    tr = f46.CaseSet.load(str(f46.ROOT / f46.STACKS["g71"][0]))
    tc = f46.train_context(tr, 1).idx
    assert set(tr.split[tc].tolist()) == {"train", "cal"} and len(tc) == 320


def test_coverage_is_the_group_mean():
    s = np.array([0.1, 0.1, 0.1, 0.9, 0.1])
    groups = np.array(["a", "a", "a", "a", "b"])
    c = f46.coverage(s, np.full(5, 0.5), groups)
    assert c["group_mean"] == pytest.approx((0.75 + 1.0) / 2) and c["overall"] == pytest.approx(0.8)
    assert c["group_min"] == 0.75


def test_bootstrap_ci_brackets_a_constant_and_resamples_groups():
    rng = np.random.default_rng(0)
    assert f46.bootstrap_ci(np.full(6, 0.2), np.array(list("aabbcc")), rng) == pytest.approx([0.2, 0.2])
    lo, hi = f46.bootstrap_ci(np.array([0.0, 0.0, 1.0, 1.0]), np.array(list("aabb")), rng)
    assert lo == 0.0 and hi == 1.0


class FakeSet:
    def __init__(self, n=100, k=5, split="test", groups=None, **over):
        self.N = n
        self.group = np.array(groups if groups is not None else [f"p{i % k}" for i in range(n)])
        self.split = np.full(n, split)
        self.sensors, self.R, self.dies = np.zeros((4, 3)), np.ones((2, 3, 3)), np.array(["top", "bot"])
        self.T = np.zeros((n, 2, 3, 3))
        self.__dict__.update(over)

    def sha256(self):
        return "abc"


@pytest.fixture
def train():
    return FakeSet(n=10, split="train", groups=[f"t{i}" for i in range(10)])


def test_test_set_check_passes(monkeypatch, train):
    monkeypatch.setitem(f46.CASE_SHA, "g71_workload", "abc")
    f46.check_test_set("g71_workload", FakeSet(), train)


@pytest.mark.parametrize("change,msg", [
    ({"split": np.array(["test"] * 99 + ["cal"])}, "not all test"),
    ({"group": np.array([f"p{i % 4}" for i in range(100)])}, "4 groups"),
    ({"group": np.array(["t0"] + [f"p{i % 4}" for i in range(99)])}, "also in train"),
    ({"sensors": np.ones((4, 3))}, "sensor sites"),
    ({"R": np.zeros((2, 3, 3))}, "R differs"),
    ({"dies": np.array(["top", "base"])}, "dies differ"),
    ({"T": np.zeros((100, 2, 4, 3))}, "map shape"),
    ({"N": 99}, "5 groups / 99 cases"),
    ({"sha": "x"}, "build.json"),
])
def test_test_set_check_refuses(monkeypatch, train, change, msg):
    monkeypatch.setitem(f46.CASE_SHA, "g71_workload", "x" if "sha" in change else "abc")
    with pytest.raises(SystemExit, match=msg):
        f46.check_test_set("g71_workload", FakeSet(**{k: v for k, v in change.items() if k != "sha"}), train)


@pytest.fixture
def live_pins(monkeypatch):
    # cases.py gained refusals after the run without changing its results (README); the other pins still bind
    p = "opentsense/bench/cases.py"
    monkeypatch.setitem(f46.PINNED, p, f46.manifest.file_sha256(str(f46.ROOT / p)))


@pytest.mark.usefixtures("live_pins")
def test_pinned_check_refuses_a_changed_input(monkeypatch):
    f46.check_pinned()
    monkeypatch.setitem(f46.PINNED, "gates/f46/dry/probe.py", "0" * 64)
    with pytest.raises(SystemExit, match="differ from the registration"):
        f46.check_pinned()


@pytest.fixture(autouse=True)
def record(monkeypatch, tmp_path):
    monkeypatch.setattr(f46, "RECORD", tmp_path / "rec")


def test_refusal_is_recorded_as_fail(monkeypatch, tmp_path):
    monkeypatch.setitem(f46.PINNED, "gates/f46/dry/probe.py", "0" * 64)
    with pytest.raises(SystemExit):
        f46.main(tmp_path / "cases", tmp_path / "out")
    rec = json.loads((tmp_path / "rec" / "result.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "FAIL" and rec["failed_control"].startswith("inputs differ")


@pytest.mark.usefixtures("live_pins")
def test_missing_case_set_is_recorded_as_fail(tmp_path):
    with pytest.raises(FileNotFoundError):
        f46.main(tmp_path / "no-cases", tmp_path / "out")
    rec = json.loads((tmp_path / "rec" / "result.json").read_text(encoding="utf-8"))
    assert rec["verdict"] == "FAIL" and rec["failed_control"].startswith("FileNotFoundError")


def test_refuses_cached_outputs(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "result.json").write_text("stale")
    with pytest.raises(SystemExit, match="not empty"):
        f46.main(tmp_path / "cases", tmp_path / "out")
    assert not (tmp_path / "rec").exists()


def test_refuses_a_second_run(tmp_path):
    (tmp_path / "rec").mkdir()
    (tmp_path / "rec" / "result.json").write_text("{}")
    with pytest.raises(SystemExit, match="runs once"):
        f46.main(tmp_path / "cases", tmp_path / "fresh-out")


class FakeFit:
    def __init__(self, value=0.0):
        self.value = value

    def fit(self, cs, idx):
        return self

    def predict(self, pub):
        return {"T": np.full((len(pub.readings), 2, 3, 3), self.value)}


class FakeCases(FakeSet):
    def __init__(self, n=8, k=2):
        super().__init__(n=n, k=k, readings=np.ones((n, 4)), sensors=np.array([[0, 0, 0], [0, 1, 1], [1, 0, 0],
                                                                               [1, 1, 1]]))

    def public(self, idx):
        return type("Pub", (), {"readings": self.readings[idx]})


def ctx_for(cs):
    z = np.zeros(cs.N)
    return SimpleNamespace(idx=np.arange(cs.N), group=cs.group, feat=z, true_pk=z, raw_pk=z, t_lim=1.0)


def test_score_tag_refuses_non_finite_predictions():
    cs = FakeCases()
    with pytest.raises(SystemExit, match="non-finite test predictions"):
        f46.score_tag(cs, 1, FakeFit(np.nan), [(np.zeros(cs.N), np.zeros(cs.N))], ctx_for(cs))


def test_score_tag_refuses_a_non_finite_half_width(monkeypatch):
    cs = FakeCases()
    monkeypatch.setattr(f46.probe, "_fit_arms", lambda s, g, ft, fe, a: (
        {arm: np.full(len(fe), np.inf if arm == "dwr_pool" else 1.0) for arm in f46.probe.ARMS}, []))
    with pytest.raises(SystemExit, match=r"non-finite half-width for \['dwr_pool'\]"):
        f46.score_tag(cs, 1, FakeFit(), [(np.zeros(cs.N), np.zeros(cs.N))], ctx_for(cs))


def test_calibrate_refuses_non_finite_scores(monkeypatch):
    cs = FakeCases(n=8, k=8)
    monkeypatch.setitem(f46.REGISTRY, "ridge_map", lambda: FakeFit(np.nan))
    with pytest.raises(SystemExit, match="seed 0: out-of-fold calibration left non-finite"):
        f46.calibrate(cs, np.arange(cs.N), 1, 0)


def test_score_tag_reports_the_oracle_outside_the_checks():
    cs = FakeCases(n=40, k=20)                   # enough calibration groups for finite half-widths
    r = f46.score_tag(cs, 1, FakeFit(), [(np.linspace(0, 1, cs.N), np.zeros(cs.N))], ctx_for(cs))
    assert set(r["guard"]["v5"]["oracle"]) == {"E", "R"} and "oracle" not in str(f46.bars.__code__.co_names)
