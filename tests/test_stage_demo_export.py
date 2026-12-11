import hashlib
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(ROOT, "docs", "stage_demo")
PILOT_SHA = "ddd0514ebcaf6476e88d94b53d0f007250c980f24229be7df69be1dcdfa3746c"


def test_pilot_export_reproduces_case_139():
    pilot = os.path.join(DEMO, "pilot.json")
    with open(pilot, "rb") as fh:
        assert hashlib.sha256(fh.read()).hexdigest() == PILOT_SHA
    spec = importlib.util.spec_from_file_location("export_pilot", os.path.join(DEMO, "export_pilot.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    diff = mod.check(pilot)
    assert max(diff.values()) < 1e-3
