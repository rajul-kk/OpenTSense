"""F61: the ASAP7 ring oscillator (G106's deck) with BSIM-CMG self-heating on.

The image's ASAP7 cards carry rth0 / cth0 / wth0 with shmod = 0. A copy of the model tree gets shmod = 1 and cth0
divided by k_cth: the steady temperature rise is rth * P and does not depend on cth; a smaller cth only shortens the
thermal time constant (about 0.3 us at the card value), so the ring settles inside a short transient. The period is
measured after t_settle as G106 measures it (rises 4-7 and 7-10, counted from t_settle). Dry check (30 Nov, TT,
25 / 85 C): k_cth 30 settled at 45 ns equals 90 ns to 0.0001 ps, and k_cth 10 at 140 ns agrees to 0.002 ps; k_cth
100 and 1000 stop at the first step (0 data rows).

Usage (in the image, repo root):
  python gates/f61/dry/sh.py probe <out.json> <corner> <k_cth> <t_settle_ns> [temps_C ...]   (k_cth 0: shmod off)
  python gates/f61/dry/sh.py sweep <out.json> <k_cth> <t_settle_ns> [unit ...]   (default: all nine)
     G106's sweep.json with the ASAP7 ring units at supplies 0.99 / 1 / 1.01 replaced by self-heating ones (the
     ones G106's derive.py reads); every other unit is G106's, unchanged. Resumes per unit.
"""
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
SRC = "/opt/spice"
G106_SWEEP = os.path.join(ROOT, "gates", "g106", "dry", "sweep.json")
SWEEP_SUPPLY = (0.99, 1.0, 1.01)
# numerics: G106's (3 periods per window, ngspice's default tolerances, 0.5 ps step) or tight (the convergence
# review's: 12 periods per window, reltol 1e-4, trtol 1, 0.25 ps step and maximum step); F61_NUMERICS selects
NUMERICS = {"g106": {"n": 3, "opts": "", "step": "0.5p", "tmax": ""},
            "tight": {"n": 12, "opts": "option reltol=1e-4 trtol=1", "step": "0.25p", "tmax": " 0 0.25p"}}


def numerics():
    return os.environ.get("F61_NUMERICS", "g106")


def model_tree(k_cth):
    """A copy of the image's model tree with shmod = 1 and cth0 / k_cth in the ASAP7 libs (k_cth 0: unchanged)."""
    d = tempfile.mkdtemp(prefix="f61spice")
    for name in os.listdir(SRC):
        (shutil.copytree if os.path.isdir(os.path.join(SRC, name)) else shutil.copy)(os.path.join(SRC, name),
                                                                                    os.path.join(d, name))
    if k_cth:
        for corner in ("tt", "ss", "ff"):
            p = os.path.join(d, "asap7", f"asap7_{corner}_osdi.lib")
            s = open(p).read()
            if not re.search(r"shmod\s*=\s*0", s):
                raise SystemExit(f"no shmod = 0 in {p}")
            s = re.sub(r"shmod\s*=\s*0", "shmod   = 1", s)
            s, n = re.subn(r"cth0\s*=\s*([-+0-9.eE]+)", lambda m: f"cth0    = {float(m.group(1)) / k_cth:.6e}", s)
            if not n:
                raise SystemExit(f"no cth0 in {p}")
            open(p, "w").write(s)
    return d


def ring(corner, vdd, temps, t_settle):
    """Periods (s) per temperature after t_settle ns, as {'ok', 'a', 'b', 'tail'}; SPICE_ROOT already set. ok: no
    abort, both windows measured at exactly the asked temperatures, finite and positive, and settled."""
    from opentsense.estimate import sensor_spice
    from opentsense.power.leak import ngspice
    deck = sensor_spice._ring_deck("asap7", corner, vdd, temps, sensor_spice.RING_STAGES, sensor_spice.RING_LOAD_F)
    nm = NUMERICS[numerics()]
    n = nm["n"]
    deck = deck.replace("tran 0.5p 4n uic", f"tran {nm['step']} {t_settle + 4.0 * (2 * n + 4) / 10:g}n{nm['tmax']} uic")
    rises = {4: 4, 7: 4 + n, 10: 4 + 2 * n}             # G106's rises 4-7 / 7-10, widened to n periods per window
    for w in ("trig", "targ"):
        deck = re.sub(rf"{w} v\(n0\) val=(\S+) rise=(\d+)",
                      lambda m: f"{w} v(n0) val={m.group(1)} td={t_settle:g}n rise={rises[int(m.group(2))]}", deck)
    if nm["opts"]:
        deck = deck.replace(".control\n", f".control\n{nm['opts']}\n", 1)
    # store only v(n0) and drop each temperature's plot once measured: ngspice keeps every plot otherwise (about
    # 4 GB at 284 ns; the step control still uses every node, so the periods do not change)
    deck = deck.replace(".control\n", ".control\nsave v(n0)\n", 1)
    deck = re.sub(r"^(meas tran b-?\d+ .*)$", r"\1\ndestroy all", deck, flags=re.M)
    out = ngspice("f61ring", deck, ("bsimcmg",))
    a, b = ({int(t): float(x) / n for t, x in re.findall(rf"^{k}(-?\d+)\s*=\s*([-+0-9.eE]+)", out, re.M)} for k in "ab")
    ok = (not sensor_spice.ABORT.search(out) and set(a) == set(b) == set(temps)
          and all(math.isfinite(v) and v > 0 for v in (*a.values(), *b.values()))
          and all(abs(a[t] - b[t]) <= sensor_spice.RING_SETTLED * b[t] for t in b))
    return {"ok": ok, "a": a, "b": b, "tail": "" if ok else out[-800:] or "(no output)"}


def setup(k_cth):
    os.environ["SPICE_ROOT"] = model_tree(float(k_cth))
    sys.path.insert(0, ROOT)


def probe(out, corner, k_cth, t_settle_ns, *temps):
    setup(k_cth)
    temps = [int(t) for t in temps] or [25, 85]
    r = ring(corner, 0.7, temps, float(t_settle_ns))
    res = {"corner": corner, "k_cth": float(k_cth), "t_settle_ns": float(t_settle_ns), "temps_C": temps,
           "numerics": numerics(),
           "period_a_s": r["a"], "period_b_s": r["b"], "tail": r["tail"]}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res))


def sweep(out, k_cth, t_settle_ns, *only):
    setup(k_cth)
    from opentsense.estimate import sensor_spice
    from opentsense.power.leak import CORNERS
    base = json.load(open(G106_SWEEP))
    res = json.load(open(out)) if os.path.exists(out) else {}
    want = {"k_cth": float(k_cth), "t_settle_ns": float(t_settle_ns), "g106_sweep_key": base["key"]}
    if numerics() != "g106":                               # absent for G106's numerics: earlier sweeps stay valid
        want["numerics"] = numerics()
    if res.get("f61") != want:
        tag = "" if numerics() == "g106" else f"/{numerics()}"
        res = {**base, "key": base["key"] + f"+sh{float(k_cth):g}@{float(t_settle_ns):g}ns{tag}", "f61": want,
               "units": dict(base["units"]), "replaced": []}
    vnom = sensor_spice.NOMINAL_V["asap7"]
    for c in CORNERS:
        for s in SWEEP_SUPPLY:
            name = f"ring/asap7/{c}/{s:g}"
            if name in res["replaced"] or (only and name not in only):
                continue
            t0 = time.time()
            r = ring(c, round(vnom * s, 6), base["temps_C"], float(t_settle_ns))
            if not r["ok"]:
                print(name, "FAILED, not stored:", r["tail"][-400:], flush=True)
                continue
            res["units"][name] = {"result": r["b"], "wall_s": round(time.time() - t0, 1)}
            res["replaced"].append(name)
            print(name, res["units"][name], flush=True)
            json.dump(res, open(out + ".tmp", "w"), indent=1)
            os.replace(out + ".tmp", out)


if __name__ == "__main__":
    {"probe": probe, "sweep": sweep}[sys.argv[1]](*sys.argv[2:])
