"""F61: the ASAP7 ring's sensor errors with self-heating, in G106's derive.json format (no SPICE here).

Two readers, both trimmed once at G106's T_TRIM (85 C) as G106's derive.py does:
  unmodelled  the reader keeps G106's TT period curve (self-heating off) while the chips self-heat: G106's
              assumption 'no self-heating' broken
  calibrated  the reader's TT curve is the self-heating one (characterised on silicon that self-heats):
              G106's derive.py run as is on the self-heating sweep
Everything but ring/asap7 is G106's derive.json, unchanged (the same sweep units feed it).

Usage (repo root): python gates/f61/derive_sh.py <sweep_sh.json> <out dir>
  writes <out>/derive_unmodelled.json and <out>/derive_calibrated.json
"""
import importlib.util
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location("g106derive", os.path.join(ROOT, "gates", "g106", "dry", "derive.py"))
derive = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(derive)
G106_SWEEP = os.path.join(ROOT, "gates", "g106", "dry", "sweep.json")
G106_DERIVE = os.path.join(ROOT, "gates", "g106", "dry", "derive.json")


def unmodelled(sw_sh, sw_off):
    """ring/asap7 entry: the reader's TT curve from sw_off, the chips' periods from sw_sh."""
    temps = np.array(sw_sh["temps_C"], float)
    i_trim = list(temps).index(derive.T_TRIM)
    vnom = derive.sensor_spice.NOMINAL_V["asap7"]
    down = max(s for s in sw_sh["supply"] if s < 1.0)
    up = min(s for s in sw_sh["supply"] if s > 1.0)
    P_tt = derive.unit(sw_off, "ring/asap7/tt/1")
    dlnP_dT = np.gradient(np.log(P_tt), temps)[i_trim]
    k = {"tt_period_s": dict(zip(map(int, temps), P_tt.tolist())), "tt_sensitivity_pct_per_K_at_trim": float(dlnP_dT * 100),
         "corner_error_K": {}, "droop_K_per_mV": {}, "droop_error_K": {}, "droop_mV": (1 - down) * vnom * 1000,
         "reader": "G106 TT curve (self-heating off); chips self-heat"}
    for c in derive.CORNERS:
        P = derive.unit(sw_sh, f"ring/asap7/{c}/1")
        p_trim = float(P[i_trim])
        k["corner_error_K"][c] = dict(zip(map(int, temps), (derive.ring_read(P_tt, temps, p_trim, P) - temps).round(3).tolist()))
        p_up, p_down = (float(derive.unit(sw_sh, f"ring/asap7/{c}/{s:g}")[i_trim]) for s in (up, down))
        k["droop_K_per_mV"][c] = float((np.log(p_down) - np.log(p_up)) / ((up - down) * vnom * 1000) / dlnP_dT)
        k["droop_error_K"][c] = float(derive.ring_read(P_tt, temps, p_trim, [p_down])[0] - derive.T_TRIM)
    return k


def main(sweep_sh, out):
    os.makedirs(out, exist_ok=True)
    sw_sh, sw_off = json.load(open(sweep_sh)), json.load(open(G106_SWEEP))
    units = {f"ring/asap7/{c}/{s:g}" for c in derive.CORNERS for s in (0.99, 1.0, 1.01)}
    if (sw_sh["f61"]["g106_sweep_key"] != sw_off["key"] or len(sw_sh["replaced"]) != len(units)
            or set(sw_sh["replaced"]) != units):
        raise SystemExit("the self-heating sweep is not complete or not built on G106's sweep")
    base = json.load(open(G106_DERIVE))
    um = {**base, "sweep_key": sw_sh["key"], "ring": {**base["ring"], "asap7": unmodelled(sw_sh, sw_off)}}
    json.dump(um, open(os.path.join(out, "derive_unmodelled.json"), "w"), indent=1)
    derive.main(sweep_sh, os.path.join(out, "derive_calibrated.json"))
    cal = json.load(open(os.path.join(out, "derive_calibrated.json")))
    for name, d in (("g106", base), ("unmodelled", um), ("calibrated", cal)):
        r = d["ring"]["asap7"]
        print(name, {c: max(abs(v) for v in e.values()) for c, e in r["corner_error_K"].items()},
              {c: round(v, 3) for c, v in r["droop_K_per_mV"].items()})


if __name__ == "__main__":
    main(*sys.argv[1:3])
