"""F61 convergence on all nine ASAP7 ring units: k_cth 30 settled 45 ns (the sweep the derives use) against k_cth 10
settled 140 ns (three times the thermal time constant and the settling time). Each difference in period is turned
into kelvin by the unit's own slope dP/dT at that temperature. Pass: every unit and temperature within 0.02 K.

Usage (repo root): python gates/f61/dry/converge.py <sweep a.json> <sweep b.json>
  b may cover a subset of a's units (the rule's rerun of the units over the limit); those units are compared.
"""
import json
import sys

import numpy as np

LIMIT_K = 0.02


def main(a, b):
    sa, sb = json.load(open(a)), json.load(open(b))
    units = sorted(sb["replaced"])
    if not units or not set(units) <= set(sa["replaced"]) or sa["temps_C"] != sb["temps_C"]:
        raise SystemExit("the two sweeps do not cover the same units and temperatures")
    temps = np.array(sa["temps_C"], float)
    worst = {}
    for u in units:
        pa = np.array([sa["units"][u]["result"][str(int(t))] for t in temps])
        pb = np.array([sb["units"][u]["result"][str(int(t))] for t in temps])
        dk = np.abs(pa - pb) / np.abs(np.gradient(pa, temps))
        worst[u] = float(dk.max())
        print(u, "max", round(worst[u], 4), "K at", int(temps[dk.argmax()]), "C")
    w = max(worst.values())
    print("worst", round(w, 4), "K:", "PASS" if w <= LIMIT_K else "FAIL", "(limit", LIMIT_K, "K)")


if __name__ == "__main__":
    main(*sys.argv[1:3])
