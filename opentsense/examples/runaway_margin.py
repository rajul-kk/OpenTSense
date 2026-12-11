"""Electrothermal loop and runaway margin on one shipped G95 case (ASAP7 LVT ibex at an 85 C ambient).

Usage: python -m opentsense.examples.runaway_margin
Solves the temperature-leakage loop at the real leakage, reports the spectral radius rho at the operating point, then
bisects the leakage scale at which the loop runs away. G95 recorded a leakage margin of 4.50x for this case.
"""
from importlib import resources

import numpy as np

from opentsense.thermal import electrothermal as et, runaway


def main():
    with resources.as_file(resources.files("opentsense.data") / "g95_lvt_k0.npz") as p, np.load(p) as d:
        c = {k: d[k] for k in d.files}
    R, dyn, t_amb = c["R"], c["dyn"], float(c["T_amb_K"])

    def leak(s):
        return et.LeakModel(c["temps_C"], c["leak"], c["tile"], len(dyn), s)

    o = runaway.classify(R, dyn, leak(1.0), t_amb, max_it=400)
    print(f"real leakage: {o.status}, peak {o.T.max() - 273.15:.2f} C, rho {o.rho:.4f}")
    s_lo, s_hi, _ = runaway.critical_scale(R, dyn, leak, t_amb, lo=1e-2, hi=1e6, rtol=1e-4, max_it=400)
    margin = np.sqrt(s_lo * s_hi)
    print(f"runaway at {margin:.2f}x the real leakage (G95: {1 / float(c['f_nominal']):.2f}x)")
    return margin


if __name__ == "__main__":
    main()
