import os

import numpy as np
import pytest

from opentsense.bench import build
from opentsense.bench.cases import CaseSet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(ROOT, "gates/g109/runs/gated/{}.npz")


@pytest.mark.parametrize("name", ["g71", "s2"])
def test_assemble_matches_g109(name):
    from scripts import build_cases as bc
    if not (os.path.isdir(bc.CPU_RUN) and os.path.exists(REF.format(name))):
        pytest.skip("G109 run inputs not on disk")
    stack, kw, *_ = bc.load_stack(name)
    cpu, split_of, norm = bc.load_cpu(bc.CPU_RUN)
    _, P_bins, meta = build.assemble([d.name for d in stack.dies], stack.grid, cpu, norm,
                                     np.random.default_rng(build.SEED), **kw)
    ref = CaseSet.load(REF.format(name))
    assert np.array_equal(np.array(P_bins, np.float32), ref.P)
    assert np.array_equal([m[0] for m in meta], ref.group)
    assert np.array_equal([m[1] for m in meta], ref.tpu_workload)
    assert np.array_equal([split_of[m[0]] for m in meta], ref.split)
