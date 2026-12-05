"""F50 part (b) estimators.py: the level-file controls accept the real train/cal rows and refuse tampered copies."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEVELS = ROOT / "gates/f50/real/dry/levels-v1.json"
pytestmark = pytest.mark.skipif(not LEVELS.exists(), reason="F50b levels file not present")


@pytest.fixture(scope="module")
def est():
    spec = importlib.util.spec_from_file_location("f50b_estimators_test", ROOT / "gates/f50/real/estimators.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def levels():
    return json.loads(LEVELS.read_text(encoding="utf-8"))


def write(tmp_path, data):
    p = tmp_path / "levels.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_real_rows_pass_and_part_a_is_loaded_by_path(est, levels, tmp_path):
    assert Path(est.part_a.__file__).parent.name == "dry"
    assert len(est.checked_windows(write(tmp_path, levels))) == len(levels["windows"])


@pytest.mark.parametrize("tamper", ["relabel", "duplicate", "run_id", "value"])
def test_tampered_rows_exit(est, levels, tmp_path, tamper):
    t = copy.deepcopy(levels)
    if tamper == "relabel":
        for w in t["windows"]:
            w["window"] = "w000"
    elif tamper == "duplicate":
        t["windows"].append(t["windows"][0])
    elif tamper == "run_id":
        t["run"] = "smoke2"
    else:
        t["windows"][5]["flop_W"] *= 1.0000001
    with pytest.raises(SystemExit):
        est.checked_windows(write(tmp_path, t))
