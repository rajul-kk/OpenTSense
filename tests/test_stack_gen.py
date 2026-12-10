"""Stack YAML generator (stack.gen) against the hand-written G71 stack."""
import os

from opentsense.stack import gen, model

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_defaults_rebuild_g71_3d(tmp_path):
    gen.main([str(tmp_path / "s.yaml")])
    assert model.load(tmp_path / "s.yaml") == model.load(os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml"))


def test_flags_change_only_what_they_name(tmp_path):
    gen.main([str(tmp_path / "s.yaml"), "--name", "thin", "--bot-um", "50", "--k-T-exp", "1.3"])
    s, g = model.load(tmp_path / "s.yaml"), model.load(os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml"))
    assert s.name == "thin" and s.layers[-1].thickness_um == 50 and s.materials["silicon"].k_T_exp == 1.3
    assert s.layers[:-1] == g.layers[:-1] and s.materials["bond"] == g.materials["bond"]
