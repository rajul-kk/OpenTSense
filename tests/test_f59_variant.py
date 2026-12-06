"""Tests for F59's BSPDN stack transform (gates/f59/variant.py)."""
import pytest

from gates.f59 import variant


def test_g71_buried_die_thinned_frontside_up_with_backside_pdn_under_it():
    st, P = variant.build("g71")
    names = [l.name for l in st.layers]
    assert names == ["spreader", "tim", "top", "bond", "bot", "bot_bspdn"]
    bot = st.layers[names.index("bot")]
    assert (bot.die, bot.thickness_um, bot.source_um, bot.source_side) == (True, 1.0, 0.5, "top")
    assert st.materials["bspdn"].k == 10.0 and set(P) == {"top", "bot"}


def test_s2_base_keeps_its_regions_and_moves_its_beol_above():
    st, _ = variant.build("s2", carrier_um=50)
    names = [l.name for l in st.layers]
    assert names[-6:] == ["ub7", "base_carrier", "base_bond_ox", "base_beol", "base", "base_bspdn"]
    base, pdn = st.layers[names.index("base")], st.layers[names.index("base_bspdn")]
    assert base.material == "air" and [r.material for r in base.regions] == ["silicon"]
    assert [r.material for r in pdn.regions] == ["bspdn"] and pdn.regions[0].rect_um == base.regions[0].rect_um


def test_unknown_parameter_is_refused():
    with pytest.raises(ValueError):
        variant.build("g71", k_bspnd=3)


def test_frontside_build_uses_the_parents_cpu_run_and_g84s_solvers(monkeypatch):
    """L135: v2 is built from G109's CPU run (G110's parent), and a BSPDN build puts G84's solvers back."""
    from gates.f59 import cases
    seen = []
    monkeypatch.setattr(cases.make_cases, "main", lambda out, spec: seen.append(
        (spec.cpu_run_dir, cases.make_cases.factor)) or {"sha256": "x"})
    g84 = cases.make_cases.factor
    cases.build(None, "unused.npz", "v2-s2")
    assert seen[-1] == (cases.G109_CPU, g84)
    monkeypatch.setattr(cases, "plumbing", lambda *a, **k: {})
    with pytest.raises(Exception):
        cases.build("no/such/root", "unused.npz", "v2-s2")      # make_cases.main is stubbed, so the record step fails
    assert cases.make_cases.factor is g84


def test_runner_refuses_missing_inputs_before_its_attempt_file(tmp_path, monkeypatch):
    from gates.f59 import run
    monkeypatch.setattr(run, "inputs", lambda out: {"gates/f59/registration.md": None})
    with pytest.raises(SystemExit, match="missing inputs"):
        run.main(str(tmp_path))
    assert not (tmp_path / "attempt").exists()
