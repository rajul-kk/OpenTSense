"""Save one G95 case (ASAP7 LVT ibex, window k0, 358.15 K) as the small data file the loop example reads.

Usage: make_loop_example.py <G95 run dir> <G92e run dir> <inst_loc.csv> <out .npz>
Runs G95's own case construction (gates/g95/sweep.py) on the PACT matrix G95 cached, so no container is needed, and
refuses to write unless the case reproduces G95's recorded margin.
"""
import json
import os
import shutil
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gates.g95 import sweep  # noqa: E402
from opentsense.power.leaklib import TEMPS  # noqa: E402
from opentsense.stack import to_pact  # noqa: E402
from opentsense.thermal import electrothermal as et, response, runaway  # noqa: E402

KIT, WIN, STACK = "asap7_lvt", "k0", "configs/stacks/g92b_asap7.yaml"


def cached_pact(stack, power, workdir, capture=False, return_src=False, **kw):
    """Stand-in for run_pact: writes PACT's config for the source map; the matrix is G95's cached capture."""
    return None, to_pact.write(stack, power, workdir)[1]


def main(g95, g92e, loc, out):
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "operator"))
        for f in ("pact.A.npz", "pact.b.npy"):
            shutil.copy(os.path.join(g95, KIT, "operator", f), os.path.join(tmp, "operator", f))
        response.run_pact = cached_pact
        R, NT, cases = sweep.load(os.path.join(g92e, KIT), loc, STACK, tmp)
    sweep.check_against_g92e(os.path.join(g92e, KIT), R, NT, cases, "hot")
    L, dyn, tl = cases[WIN]
    t_amb = sweep.AMBIENT["hot"]

    def mk(s):
        return et.LeakModel(TEMPS, L, tl, NT, s)

    s_lo, s_hi, _ = runaway.critical_scale(R, dyn, mk, t_amb, lo=1e-2, hi=1e6, rtol=sweep.RTOL, **sweep.NEWTON)
    f = float(1 / np.sqrt(s_lo * s_hi))
    want = json.load(open(os.path.join(g95, KIT, f"sweep_{KIT}.json")))["windows"][WIN]["f_nominal"]
    if abs(f - want) > 1e-9:
        raise SystemExit(f"f_nominal {f!r} differs from G95's {want!r}; not written")
    np.savez_compressed(out, R=R, dyn=dyn, leak=L, tile=tl, temps_C=np.array(TEMPS, float), T_amb_K=t_amb,
                        f_nominal=want)
    print("wrote", out, "f_nominal", want)


if __name__ == "__main__":
    main(*sys.argv[1:5])
