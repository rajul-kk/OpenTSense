"""F49 dry, step 1 (train/cal programs only, G84's pinned split): per-window, per-bank DRAM energy for S2's DRAM dies.

G81f's step 2 kept only whole-program bank shares. This reruns its chain (G81e step-1 request trace -> H1 cache ->
LPDDR4 controller -> G81f's refitted energy model) with the same package functions and keeps `bank` (windows x 8)
and `io` per window. Each DRAM die d gets its own controller schedule, seed d+1 (G81e's bank-hash salt and refresh
phase rule): eight pseudo-channels carrying the same program's traffic (declared assumption).

The CPU clock is G109's TT clock (1,400 ps, 0.714 GHz), so a 1,000-cycle window lasts as long as G109's; G81f ran at
1 GHz. Control (can fail): at 1 GHz, seeds 0-5 must reproduce G81f's stored s<k>_total_J and s<k>_dyn_J (rel 1e-9).

Resumable per program (<prog>.npz written atomically, json last). Usage:
python gates/f49/dry/banks.py <out dir> [program ...]      (default: all train/cal programs)
"""
import gzip
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from opentsense import manifest
from opentsense.power import cache, dramctl, dramenergy

STEP1 = ROOT / "gates/g81e/runs/step1-main"
G81F = ROOT / "gates/g81f/runs/main"
FIT = ROOT / "gates/g81f/dry/fit_energy2.json"
SPLIT = ROOT / "gates/g84/dry/cases.json"
TT = ROOT / "gates/g81b/runs/g109-ibex-tt"          # G109 TT timelines: the windows to keep
REF = ROOT / "gates/g81b/record/result.json"          # program cycle counts, as G81e step 2 used them
WINDOW_CPU = 1000
TT_GHZ = 1 / 1.4
DIES = 8
TOL = 1e-9


def read_trace(path):
    c, p, w, a = [], [], [], []
    with gzip.open(path, "rt") as f:
        for line in f:
            x = line.split()
            c.append(int(x[0])); p.append(x[1]); w.append(x[2] == "1"); a.append(int(x[3], 16))
    return np.array(c, np.int64), np.array(p), np.array(w, bool), np.array(a, np.int64)


def seed_args(s):
    """G81e step 2's rule: seed 0 nominal (no hash, refresh phase 0); seed s: salt s, phase s*997 mod tREFI."""
    return (None, 0) if s == 0 else (s, s * 997 % dramctl.LPDDR4_3200["t"]["REFI"])


def window_energy(txn, model, cycles, ghz, s):
    """dramenergy.windows over windows of WINDOW_CPU CPU cycles, edges as G81e step 2 sets them."""
    salt, phase = seed_args(s)
    tr = dramctl.schedule(txn, cpu_ghz=ghz, ref_phase=phase, bank_salt=salt, end_cycle=cycles)
    bad = dramctl.check(tr)
    if bad:
        raise RuntimeError(f"controller trace violates timing (seed {s}): {bad[:3]}")
    per = WINDOW_CPU / (ghz * 1e9) / tr.spec["t"]["tCK"]
    end, last = int(tr.time.max()), int(tr.time[tr.cmd != "END"].max())
    n = int(np.ceil(max(cycles / (ghz * 1e9) / tr.spec["t"]["tCK"], last + 1) / per))
    e = dramenergy.windows(tr, model, np.append(np.arange(n) * per, end))
    return e, end * tr.spec["t"]["tCK"]


def control(name, txn, model, cycles):
    """Max relative difference to G81f's stored arrays at 1 GHz, seeds 0-5."""
    z = np.load(G81F / f"{name}_H1.npz")
    worst = 0.0
    for s in range(6):
        e, _ = window_energy(txn, model, cycles, 1.0, s)
        dyn = e["dyn_bank"].sum(1) + e["dyn_io"]
        for mine, ref in ((e["total"], z[f"s{s}_total_J"]), (dyn, z[f"s{s}_dyn_J"])):
            if mine.shape != ref.shape:
                raise RuntimeError(f"{name} seed {s}: {mine.shape} windows vs G81f {ref.shape}")
            worst = max(worst, float(np.max(np.abs(mine - ref) / np.maximum(np.abs(ref), 1e-30))))
    return worst


def program(name, model, cycles):
    t0 = time.time()
    res = cache.h1(*read_trace(STEP1 / name / "req.txt.gz"))
    ctl = control(name, res.txn, model, cycles)
    if ctl > TOL:
        raise RuntimeError(f"{name}: does not reproduce G81f at 1 GHz (max rel diff {ctl:.3g})")
    # keep G109's windows only: a controller backlog past the program's end gets windows of its own (G81e step 2),
    # which no Ibex window matches; their energy share is recorded
    n = len(np.loadtxt(TT / name / "timeline.csv", delimiter=","))
    arrays, durs, dropped = {}, [], []
    for d in range(DIES):
        e, dur = window_energy(res.txn, model, cycles, TT_GHZ, d + 1)
        if len(e["io"]) < n:
            raise RuntimeError(f"{name} die {d}: {len(e['io'])} windows, fewer than G109's {n}")
        dropped.append(float(e["total"][n:].sum() / e["total"].sum()))
        arrays[f"d{d}_bank_J"], arrays[f"d{d}_io_J"] = e["bank"][:n], e["io"][:n]
        arrays[f"d{d}_dyn_J"] = (e["dyn_bank"].sum(1) + e["dyn_io"])[:n]
        durs.append(dur)
    return arrays, {"txn": len(res.txn.cycle), "windows": n, "backlog_energy_share": dropped, "trace_s": durs,
                    "control_max_rel": ctl, "window_s": WINDOW_CPU / (TT_GHZ * 1e9), "wall_s": round(time.time() - t0, 1)}


def compute(out_dir, progs):
    """Write <prog>.npz + <prog>.json for each program into out_dir, resuming on matching inputs.

    No split check here: the dry's `main` allows train/cal only; the gated `../run.py` passes every program."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    model = dramenergy.Model(**json.loads(FIT.read_text(encoding="utf-8"))["model"])
    ref = json.loads(REF.read_text(encoding="utf-8"))["programs"]
    code = {str(p.relative_to(ROOT)).replace(os.sep, "/"): manifest.file_sha256(str(p))
            for p in (Path(__file__), FIT, REF, ROOT / "opentsense/power/cache.py", ROOT / "opentsense/power/dramctl.py",
                      ROOT / "opentsense/power/dramenergy.py")}
    for p in progs:
        done = out / f"{p}.json"
        trace = STEP1 / p / "req.txt.gz"
        inputs = {**code, "trace": manifest.file_sha256(str(trace)),
                  "timeline": manifest.file_sha256(str(TT / p / "timeline.csv")),
                  "g81f_ref": manifest.file_sha256(str(G81F / f"{p}_H1.npz"))}
        if done.exists():
            kept = json.loads(done.read_text(encoding="utf-8"))
            if kept["inputs"] != inputs or kept.get("npz_sha256") != manifest.file_sha256(str(out / f"{p}.npz")):
                sys.exit(f"{p}: kept output was made from other inputs or has changed; use a new out dir")
            continue
        arrays, info = program(p, model, int(ref[p]["run"]["cycles"]))
        tmp = out / f"{p}.tmp.npz"
        np.savez_compressed(tmp, **arrays)
        os.replace(tmp, out / f"{p}.npz")
        sha = manifest.file_sha256(str(out / f"{p}.npz"))
        done.write_text(json.dumps({**info, "inputs": inputs, "npz_sha256": sha}, indent=1), encoding="utf-8")
        print(p, info["windows"], "windows", info["txn"], "txn", f"control {info['control_max_rel']:.2g}",
              info["wall_s"], "s", flush=True)


def main(out_dir, *progs):
    by = json.loads(SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    allowed = sorted(set(by["train"]) | set(by["cal"]))
    progs = list(progs) or allowed
    bad = [p for p in progs if p not in allowed]
    if bad:
        sys.exit(f"refusing non-train/cal programs: {bad}")
    compute(out_dir, progs)


if __name__ == "__main__":
    main(*sys.argv[1:])
