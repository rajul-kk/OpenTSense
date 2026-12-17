"""F61 tight pair (owner, 2 Dec): does the self-heating shift survive tighter numerics?

Merges the two tight SH lanes (tight/sh_a.json, tight/sh_b.json) into tight/sh.json, then compares, per ASAP7 ring
unit and temperature, the SH - off period shift at tight numerics (tight/sh.json - tight/off.json) with the shift
the registered design uses (dry/sweep_sh.json - G106's sweep.json, default numerics). Shifts in ps and in K at the
ring's TT sensitivity at the 85 C trim (G106's derive). Writes tight/pair_delta.json.
Usage (opentsense/): python gates/f61/dry/pair_delta.py
"""
import json
import os

import numpy as np

import derive_sh  # noqa: E402  (gates/f61, on sys.path below)

D = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(D, "tight")


def merged():
    a, b = (json.load(open(os.path.join(T, f))) for f in ("sh_a.json", "sh_b.json"))
    assert a["f61"] == b["f61"] and a["key"] == b["key"], "lanes differ in settings"
    units = {**a["units"], **{u: b["units"][u] for u in b["replaced"]}}
    sh = {**a, "units": units, "replaced": sorted(set(a["replaced"]) | set(b["replaced"]))}
    json.dump(sh, open(os.path.join(T, "sh.json"), "w"), indent=1)
    return sh


def main():
    sh, off = merged(), json.load(open(os.path.join(T, "off.json")))
    sh_def, off_def = json.load(open(os.path.join(D, "sweep_sh.json"))), json.load(open(derive_sh.G106_SWEEP))
    d = derive_sh.derive
    names = sorted(f"ring/asap7/{c}/{s:g}" for c in d.CORNERS for s in (0.99, 1.0, 1.01))
    assert set(sh["replaced"]) == set(off["replaced"]) == set(names), "tight pair incomplete"
    temps = np.array(sh["temps_C"], float)
    i = list(temps).index(d.T_TRIM)
    P_tt = d.unit(off, "ring/asap7/tt/1")
    ps_per_K = float(np.gradient(P_tt, temps)[i] * 1e12)
    out = {"ps_per_K_at_trim": ps_per_K, "temps_C": temps.tolist(), "units": {}}
    for n in names:
        tight = (d.unit(sh, n) - d.unit(off, n)) * 1e12
        dflt = (d.unit(sh_def, n) - d.unit(off_def, n)) * 1e12
        out["units"][n] = {"tight_shift_ps": tight.round(5).tolist(), "default_shift_ps": dflt.round(5).tolist(),
                           "diff_K_max": float(np.abs(tight - dflt).max() / ps_per_K),
                           "off_numerics_K_max": float(np.abs(d.unit(off, n) - d.unit(off_def, n)).max() * 1e12 / ps_per_K)}
        u = out["units"][n]
        print(f"{n:20} SH shift tight {tight.min():.3f}..{tight.max():.3f} ps  default {dflt.min():.3f}..{dflt.max():.3f}"
              f"  |diff| max {u['diff_K_max']:.3f} K  off numerics offset {u['off_numerics_K_max']:.3f} K")
    out["diff_K_max_all"] = max(u["diff_K_max"] for u in out["units"].values())
    json.dump(out, open(os.path.join(T, "pair_delta.json"), "w"), indent=1)
    print(f"ps/K at trim {ps_per_K:.4f}; worst |tight - default| SH shift {out['diff_K_max_all']:.3f} K")


if __name__ == "__main__":
    main()
