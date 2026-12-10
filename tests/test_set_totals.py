"""bench.tiling.set_totals: SRAM macros at CACTI power, as F55 built them."""
import json
import os

import numpy as np
import pytest

from opentsense.bench import tiling
from opentsense.power import maps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G75 = os.path.join(ROOT, "gates", "g75", "runs", "main", "power", "cva6_k0.txt")
F55 = os.path.join(ROOT, "gates", "f55", "record", "gated", "power.json")


def test_set_totals_replaces_only_the_named_lines():
    inst = {"a\\[0\\]": (1.0, 2.0, 0.5, 3.5), "b": (0.1, 0.1, 0.0, 0.2)}
    out, names = tiling.set_totals(inst, {"a[0]": 0.75})
    assert out == {"a\\[0\\]": (0.0, 0.0, 0.0, 0.75), "b": inst["b"]} and names == ["a\\[0\\]"]


@pytest.mark.skipif(not (os.path.exists(G75) and os.path.exists(F55)), reason="G75 report or F55 record not present")
def test_matches_f55_macro_replacement():
    from gates.f55.dry import maps as dmaps
    inst, _ = maps.read_power(G75)
    pw = json.load(open(F55))["k0"]
    want, wnames = dmaps.replace_macros(inst, pw, ("itrs-hp", 1.0))
    got, names = tiling.set_totals(inst, {m: r["itrs-hp"]["total_W"] for m, r in pw.items()})
    assert got == want and names == wnames
    assert sum(got[n][3] for n in names) == pytest.approx(np.sum([r["itrs-hp"]["total_W"] for r in pw.values()]))
