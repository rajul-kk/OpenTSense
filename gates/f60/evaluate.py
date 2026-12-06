"""Score F60 from <run>/<design>/k<K>/<window>/ against registration.md, with G97's per-window scoring.

Per design and factor: G97's validity checks and worst tile squeeze (gates/g97/evaluate.py `window`), plus F60's
checks: the 14 SCALED lines with the registered factors and G97's tech values, K = 1 identical to G97's voltage
files, and per window squeeze(1) < squeeze(3) < squeeze(10) < squeeze(30) <= K x squeeze(1) (fixed currents, every
layer factor in [1, K]). Gated: K = 10, native power, both designs: every window's worst tile squeeze < 17.5 mV.
Reported: every factor at native power and at G84's density (each window's factor applied before the maximum).

Usage (repo root): python gates/f60/evaluate.py <run dir>
"""
import importlib.util
import json
import math
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense import manifest  # noqa: E402
from opentsense.power import maps  # noqa: E402

_spec = importlib.util.spec_from_file_location("g97evaluate", os.path.join(ROOT, "gates", "g97", "evaluate.py"))
g97 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g97)

KS = (1, 3, 10, 30)
GATED_K = 10
THRESHOLD_MV = 1e3 * g97.SQUEEZE_FRAC * g97.VDD          # 17.5 mV
G97_RUNS = {"ibex": "gates/g97/runs/main", "tpu": "gates/g97/runs/tpu"}
DENSITY = {"ibex": {w: 1.57 for w in g97.DESIGNS["ibex"][1]}, "tpu": {"W1": 3.35, "W2": 3.28, "W3": 3.06}}
TECH_R = {"M1": 1.2675150032001674, "M2": 0.5348286013503124, "M3": 0.5631660014218575, "M4": 0.4328760010929068,
          "M5": 0.45584400115089546, "M6": 0.38014720095977944, "M7": 0.4003072010106785, "V1": 17.2, "V2": 17.2,
          "V3": 17.2, "V4": 11.799999999999999, "V5": 11.799999999999999, "V6": 8.200000000000001,
          "V7": 8.200000000000001}
SCALED = re.compile(r"^SCALED (\S+) (\S+) -> (\S+)$", re.M)


def scaled_ok(log, k):
    """The run scaled exactly the registered layers, from G97's tech values, by K (low) or sqrt(K) (mid)."""
    got = {n: (float(a), float(b)) for n, a, b in SCALED.findall(log)}
    if set(got) != set(TECH_R):
        return False
    for n, (r0, r1) in got.items():
        f = k if int(n[1]) <= 3 else math.sqrt(k)
        if r0 != TECH_R[n] or not math.isclose(r1, r0 * f, rel_tol=1e-6):
            return False
    return True


def inputs_ok(d, design, w):
    """The window's inputs, hashed by run.sh before PDNSim ran, are the code, layout and VCD on disk now."""
    try:
        pairs = [line.split(None, 1) for line in open(os.path.join(d, "inputs.sha256")) if line.strip()]
        rec = {p.strip().lstrip("*"): h for h, p in pairs}      # sha256sum: "<hash> [*]<path>"
    except (OSError, ValueError):
        return False
    tag = g97.DESIGNS[design][0]
    need = {"gates/f60/ir_scaled.tcl", "gates/f60/run.sh", "docker/versions.env",
            f"../../_build/g99/asap7-{tag}/results/asap7/{design}/base/6_final.odb"}
    if w != "def":
        need.add(f"gates/g100/runs/{tag}/sim/{design}/{w}.vcd")
    return need <= set(rec) and all(os.path.exists(os.path.join(ROOT, p))
                                    and manifest.file_sha256(os.path.join(ROOT, p)) == h for p, h in rec.items())


def main(run):
    files = ["gates/f60/registration.md", "gates/f60/ir_scaled.tcl", "gates/f60/run.sh", "gates/f60/evaluate.py",
             "gates/g97/evaluate.py", "gates/g96/dry/load_routed.tcl", "docker/versions.env"]
    hashes = {p: manifest.file_sha256(os.path.join(ROOT, p)) for p in files}
    out, valid = {"designs": {}}, True
    for design in ("ibex", "tpu"):
        windows, rec, loc, inp = g97.inputs(design)
        hashes.update({f"{design}/{k}": manifest.file_sha256(os.path.join(ROOT, p)) for k, p in inp.items()
                       if not k.startswith("gates/g97/")})
        g100 = json.load(open(os.path.join(ROOT, rec, "result.json")))
        box, pos = maps.read_locations(os.path.join(ROOT, loc))
        pmaps = np.load(os.path.join(ROOT, rec, "maps.npz"))
        per_k, sq = {}, {}
        for k in KS:
            res = {}
            for w in windows:
                d = os.path.join(run, design, f"k{k}", w)
                r, _ = g97.window(d, g100[w]["total_W"], box, pos, pmaps[w])
                r["scaled_ok"] = scaled_ok(open(os.path.join(d, "ir.log")).read(), k)
                r["inputs_ok"] = inputs_ok(d, design, w)
                res[w] = r
                sq[k, w] = r["FULL"]["worst_tile_squeeze_mV"]
            ok = all(all(res[w]["valid"].values()) and res[w]["scaled_ok"] and res[w]["inputs_ok"] for w in windows)
            native = max(sq[k, w] for w in windows)
            dense = max(sq[k, w] * DENSITY[design][w] for w in windows)
            per_k[f"k{k}"] = {"valid": ok, "worst_tile_squeeze_mV": native, "share_of_vdd": native / 1e3 / g97.VDD,
                              "density_scaled_worst_mV": dense, "ratio_to_k1": {w: sq[k, w] / sq[1, w] for w in windows},
                              "native_decision": "nominal-VDD maps stand" if native < THRESHOLD_MV else "IR matters",
                              "density_decision": "nominal-VDD maps stand" if dense < THRESHOLD_MV else "IR matters",
                              "windows": res}
            valid &= ok
        parity = all(manifest.file_sha256(os.path.join(run, design, "k1", w, f)) ==
                     manifest.file_sha256(os.path.join(ROOT, G97_RUNS[design], w, f))
                     for w in windows for f in ("v_VDD_FULL.csv", "v_VSS_FULL.csv"))
        mono = all(sq[1, w] < sq[3, w] < sq[10, w] < sq[30, w] and all(sq[k, w] <= k * sq[1, w] * (1 + 1e-4) for k in KS)
                   for w in windows)
        out["designs"][design] = {"parity_k1_g97": parity, "monotone_and_bounded": mono, "factors": per_k}
        valid &= parity and mono
    gated = {d: out["designs"][d]["factors"][f"k{GATED_K}"]["worst_tile_squeeze_mV"] for d in ("ibex", "tpu")}
    out.update({"valid": bool(valid), "threshold_mV": THRESHOLD_MV, "gated_k": GATED_K, "gated_worst_mV": gated,
                "verdict": "INCONCLUSIVE" if not valid else
                ("PASS" if all(v < THRESHOLD_MV for v in gated.values()) else "FAIL")})
    manifest.write_json(out, os.path.join(run, "result.json"))
    manifest.write(os.path.join(run, "manifest.json"), {"gate": "F60", "inputs_sha256": hashes})
    print(out["verdict"], {d: round(v, 2) for d, v in gated.items()},
          {d: {k: round(v["worst_tile_squeeze_mV"], 2) for k, v in out["designs"][d]["factors"].items()}
           for d in ("ibex", "tpu")})


if __name__ == "__main__":
    main(sys.argv[1])
