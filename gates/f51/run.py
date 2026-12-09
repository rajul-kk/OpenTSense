"""F51 part (a) run: conformal margins on S2's DRAM dies under real DRAM traffic, on programs never seen in fitting.

Design: draft.md "Part (a) dry design", "Bars review", "Fresh programs". One script, two modes:
  gated  programs = the BEEBS roster (capture/runs/v2), case seed 5152, out gates/f51/runs/main, once only;
         pins.json must have the registered sha256 (passed on the command line), and every input it pins and the
         simulator image id must match at start and end; the simulator is launched by that image id.
  dry    programs = F46's 5 (spent; F46's capture), case seed 89 (F46's), out under gates/f51/dry/; the seeded
         arm must then equal F46's `s2_workload` (sha 987199d6...), which checks the seeded recipe end to end.
Stages (any failure before scoring writes an INCONCLUSIVE record with the reason):
  1. pre-seal: F49's DRAM chain on the 16 train+cal programs equals `f49/dry/banks-v3` bit for bit; this file's
     recipe fed G109's inputs gives G109's `s2` and F49's `s2_real` array for array; PACT plumbing <= PLUMB_K.
  2. request traces of the programs (G81e's step-1 simulator on the capture's hex); each run's cycle count must
     equal the capture's windowed run.
  3. per-window, per-bank DRAM energies (`f49/dry/banks.py` chain at G109's TT clock, dies d0-d7 seeds 1-8, the
     controller's timing check on every die); scaled by `make_cases.dram_maps` with G84's 12 train programs only.
  4. paired test sets (one seed): `seeded` (F46's recipe) and `real` (seeded draws still run, then the DRAM dies
     replaced, as make_cases does).
  5. scoring (F46's procedure): ridge_map, out-of-fold max-over-map scores over train+cal (4 grouped folds, seeds
     0-2), dwr_pool at alpha 0.10 and ctrl_median at 0.50, coverage per program then the equal-weight mean, per seed
     then the seed mean. Arms: refit (s2_real fit/cal -> real test; gated), frozen (s2 fit/cal -> real test) and
     seeded (s2 fit/cal -> seeded test), both reported.
Verdict: INCONCLUSIVE if any validity check fails or refit ctrl_median >= 0.75 on d0, d1 or d2; else PASS iff refit
dwr_pool >= 0.75 on each of d0, d1, d2; FAIL otherwise. A crash after start still writes the record, as FAIL
(a `started` marker with no result.json, e.g. after power loss, is also a FAIL).
Usage (from opentsense/, default thread settings as F49's builds): python gates/f51/run.py dry <out dir>  |  gated gates/f51/runs/main <pins.json sha256>
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gates/g84"))
import make_cases as mc  # G84/G109's builder

from gates.f46 import build_cases as bc
from gates.f46.dry import probe
from gates.f49 import run as f49
from gates.f49.dry import banks
from gates.g110.run import _sanitise_json
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY
from opentsense.power import cache, dramenergy

MODES = {
    "gated": {"programs": ("bs", "cover", "newlib-log", "qsort", "qurt"), "capture": ROOT / "gates/f51/capture/runs/v2",
              "seed": 5152, "out": ROOT / "gates/f51/runs/main"},
    "dry": {"programs": bc.F46_PROGRAMS, "capture": bc.F46_RUN, "seed": bc.SEEDS["workload"], "out": None},
}
S2_SEEDED_SHA = "987199d61d08503e44c5ce60a60423747b659ea39035e590b564d2923bcad2bf"   # F46 cases/v1 s2_workload
STEP1_SIM = "gates/g81e/runs/step1-main/sim/obj/simv"
F49_GATED_BANKS = ROOT / "gates/f49/runs/gated/banks"
S2_REAL = ROOT / "gates/f49/runs/gated/s2_real.npz"
S2_SEEDED = ROOT / "gates/g109/runs/gated/s2.npz"
PINS = ROOT / "gates/f51/pins.json"
IMAGE = "opentsense:g93a"          # the request-trace simulator image (its id is pinned)
GATED_DIES = ("d0", "d1", "d2")
BAR, CTRL_BAR, ALPHA = 0.75, 0.75, probe.ALPHA
PLUMB_K = bc.PLUMB_K     # 0.01 K, F46's
MAX_CYCLES = 20_000_000
RESULT = re.compile(r"RESULT result=(\w+) done=(\d+) .*cycles=(\d+)")


class Invalid(Exception):
    """A validity check failed: the record is INCONCLUSIVE with this reason."""


def run_cycles(log):
    m = RESULT.search(Path(log).read_text(errors="replace"))
    if not m or m.group(1) != "00000000" or m.group(2) != "1":
        raise Invalid(f"{log}: no verified RESULT line")
    return int(m.group(3))


def traces(out, capture, progs, image):
    """G81e step-1 request trace per program (docker image `image`, an id; 2 at a time); {program: (trace, cycles)}."""
    repo = ROOT.as_posix()          # D:/... for Docker Desktop (a bare `bash` here may be WSL's, giving /mnt/d/...)
    rel = out.relative_to(ROOT).as_posix()
    cap = capture.relative_to(ROOT).as_posix()
    cmd = [f"mkdir -p {p} && cd {p} && /work/{STEP1_SIM} +hex=/work/{cap}/sw/{p}.hex +max={MAX_CYCLES} "
           f"+reqlog=req.txt > run.log 2>&1 && gzip -f req.txt" for p in progs]
    (out / "traces").mkdir()

    def sim(c):
        return subprocess.run(["docker", "run", "--rm", "-v", f"{repo}:/work", "-w", f"/work/{rel}/traces",
                               image, "bash", "-c", c], env={**os.environ, "MSYS_NO_PATHCONV": "1"}).returncode

    with ThreadPoolExecutor(2) as pool:
        if any(pool.map(sim, cmd)):
            raise Invalid("a request-trace simulation failed")
    got = {}
    for p in progs:
        n = run_cycles(out / "traces" / p / "run.log")
        if n != run_cycles(capture / p / "run.log"):
            raise Invalid(f"{p}: trace run {n} cycles, capture run {run_cycles(capture / p / 'run.log')}")
        got[p] = (out / "traces" / p / "req.txt.gz", n)
    return got


def timeline_rows(path, cycles):
    """Rows of a capture timeline whose windows are the DRAM chain's: row i ends at cycle 1000 (i + 1); the last,
    partial row carries the simulator's final cycle negated (G81b's regions.py), which is the run's cycle count + 1
    on every F46 and F51 capture. Returns the row count."""
    c = np.loadtxt(path, delimiter=",", ndmin=2)[:, 0].astype(np.int64)
    if not (np.array_equal(c[:-1], np.arange(1, len(c)) * banks.WINDOW_CPU) and -c[-1] == cycles + 1
            and (len(c) - 1) * banks.WINDOW_CPU <= cycles + 1 <= len(c) * banks.WINDOW_CPU):
        raise Invalid(f"{path}: windows are not 1000-cycle steps ending at the run's cycle count")
    return len(c)


def fresh_banks(out_dir, capture, tr, model):
    """banks.program's chain (no G81f reference exists for these programs): <p>.npz + <p>.json per program."""
    info_all = {}
    for p, (trace, cycles) in tr.items():
        res = cache.h1(*banks.read_trace(trace))
        n = timeline_rows(capture / p / "timeline.csv", cycles)
        arrays, dropped = {}, []
        for d in range(banks.DIES):
            try:
                e, _ = banks.window_energy(res.txn, model, cycles, banks.TT_GHZ, d + 1)
            except RuntimeError as ex:          # the controller's timing check: a validity failure
                raise Invalid(f"{p} die {d}: {ex}") from ex
            if len(e["io"]) < n:
                raise Invalid(f"{p} die {d}: {len(e['io'])} DRAM windows, fewer than its {n} timeline rows")
            dropped.append(float(e["total"][n:].sum() / e["total"].sum()))
            if not np.isfinite(dropped[-1]):          # reported diagnostic (no bar), but must be finite
                raise Invalid(f"{p} die {d}: non-finite backlog energy share")
            arrays[f"d{d}_bank_J"], arrays[f"d{d}_io_J"] = e["bank"][:n], e["io"][:n]
            arrays[f"d{d}_dyn_J"] = (e["dyn_bank"].sum(1) + e["dyn_io"])[:n]
        np.savez_compressed(out_dir / f"{p}.npz", **arrays)
        info = {"windows": n, "window_s": banks.WINDOW_CPU / (banks.TT_GHZ * 1e9), "txn": len(res.txn.cycle),
                "backlog_energy_share": dropped, "cycles": cycles}
        (out_dir / f"{p}.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
        info_all[p] = info
    return info_all


def substitute(ctx, powers, meta, dmaps):
    """Replace the DRAM dies of each case with its program segment's real map (make_cases' s2 branch)."""
    seg, out, P_bins = {}, [], []
    for pm, (p, _) in zip(powers, meta):
        si = seg[p] = seg.get(p, -1) + 1
        new = dmaps[p][si] | {"base": pm["base"]} if p in dmaps else pm     # no energies: seeded maps (make_cases)
        out.append(new)
        P_bins.append([[new[d][r, c].sum() for r, c in ctx["bins"]] for d in ctx["dies"]])
    return out, P_bins


def build_pair(ctx, progs, dyn, tl, med, dmaps, seed, split, tag):
    """(seeded, real) CaseSets from one seed: identical draws, so identical sensor noise."""
    rng = np.random.default_rng(seed)
    powers, P_bins, meta = bc.workload_powers(ctx, progs, dyn, tl, med, rng)
    state = rng.bit_generator.state
    seeded = bc.case_set(ctx, powers, P_bins, meta, rng, split, tag)
    rng.bit_generator.state = state
    rp, rb = substitute(ctx, powers, meta, dmaps)
    real = bc.case_set(ctx, rp, rb, meta, rng, split, tag)
    return seeded, real


def noise(cs):
    """Sensor noise per case: readings minus the map at the sensor sites (float32 maps)."""
    s = cs.sensors
    return cs.readings - cs.T[:, s[:, 0], s[:, 1], s[:, 2]]


def same_arrays(a, b):
    return set(a.a) == set(b.a) and all(a.a[k].shape == b.a[k].shape and np.array_equal(a.a[k], b.a[k])
                                        for k in set(b.a) - {"tag"})


def dmaps_for(dram_dir, progs, tl, norm, ctx, hashed):
    i0, i1, j0, j1 = ctx["box"]
    nx, ny = ctx["stack"].grid
    core = [d for d in ctx["dies"] if d != "base"]
    return mc.dram_maps(str(dram_dir), progs, {p: len(tl[p]) for p in progs}, norm, core, (ny, nx), (i0, i1, j0, j1), hashed)


def calibrate(cs, rows, seed):
    """Out-of-fold max-over-map scores (len(rows), dies) over whole groups (f46/run.py calibrate, every die)."""
    s = np.full((len(rows), cs.T.shape[1]), np.nan)
    for fi, ev in probe.group_splits(cs.group[rows], probe.N_FOLDS, seed):    # raises if a group leaks
        th = REGISTRY["ridge_map"]().fit(cs, rows[fi]).predict(cs.public(rows[ev]))["T"]
        s[ev] = np.abs(cs.T[rows[ev]] - th).max((2, 3))
    if not np.isfinite(s).all():
        raise Invalid("non-finite out-of-fold calibration scores")
    return s


def score_arm(fit_cs, test_cs):
    """Coverage per die (dwr_pool, ctrl_median): per program, per seed; equal-weight mean; half-widths."""
    rows = np.flatnonzero(np.isin(fit_cs.split, ["train", "cal"]))
    th = REGISTRY["ridge_map"]().fit(fit_cs, rows).predict(test_cs.public(np.arange(test_cs.N)))["T"]
    s = np.abs(test_cs.T - th).max((2, 3))
    if not (np.isfinite(th).all() and np.isfinite(s).all()):
        raise Invalid("non-finite test predictions or errors")
    progs = sorted(set(test_cs.group.tolist()))
    out = {}
    cals = [calibrate(fit_cs, rows, seed) for seed in probe.SEEDS]
    for k, d in enumerate(str(x) for x in test_cs.dies):
        out[d] = {}
        for arm in ("dwr_pool", "ctrl_median"):
            per_seed, widths = [], []
            for s_cal in cals:
                q = (probe.dwr_quantile(s_cal[:, k], fit_cs.group[rows], ALPHA) if arm == "dwr_pool"
                     else probe.conformal_q(s_cal[:, k], 0.50))
                if not np.isfinite(q):
                    raise Invalid(f"non-finite half-width ({d}, {arm})")
                widths.append(float(q))
                per_seed.append({p: float((s[test_cs.group == p, k] <= q).mean()) for p in progs})
            per_prog = {p: float(np.mean([r[p] for r in per_seed])) for p in progs}
            out[d][arm] = {"group_mean": float(np.mean([np.mean(list(r.values())) for r in per_seed])),
                           "per_seed": [float(np.mean(list(r.values()))) for r in per_seed],
                           "group_min": min(per_prog.values()), "per_program": per_prog, "half_width_K": widths}
        out[d]["median_err_K"] = float(np.median(s[:, k]))
    return out


def die_power(cs, rows):
    """Per case: mean DRAM-die power over d0-d7 (W), the base die's power (W)."""
    P = cs.P.astype(float)[rows].sum(2)
    core = [i for i, d in enumerate(cs.dies) if str(d) != "base"]
    return P[:, core].mean(1), P[:, [i for i, d in enumerate(cs.dies) if str(d) == "base"][0]]


def power_tags(real_test, s2_real):
    """Each test program's mean DRAM-die power against the 15 active train+cal programs' range (two-sided)."""
    tc = np.flatnonzero(np.isin(s2_real.split, ["train", "cal"]) & (s2_real.group != "idle"))
    dram_tc, _ = die_power(s2_real, tc)
    means = {p: float(dram_tc[s2_real.group[tc] == p].mean()) for p in set(s2_real.group[tc].tolist())}
    lo, hi = min(means.values()), max(means.values())
    dram, base = die_power(real_test, np.arange(real_test.N))
    tags = {}
    for p in sorted(set(real_test.group.tolist())):
        m = real_test.group == p
        v = float(dram[m].mean())
        tags[p] = {"dram_die_W_mean": v, "dram_die_W_seg_max": float(dram[m].max()), "base_W_mean": float(base[m].mean()),
                   "dram_power_range": "below" if v < lo else "above" if v > hi else "within"}
    return {"train_cal_range_W": [lo, hi], "programs": tags}


def verdict(checks, refit):
    if not all(checks.values()):
        return "INCONCLUSIVE"
    if any(refit[d]["ctrl_median"]["group_mean"] >= CTRL_BAR for d in GATED_DIES):
        return "INCONCLUSIVE"
    return "PASS" if all(refit[d]["dwr_pool"]["group_mean"] >= BAR for d in GATED_DIES) else "FAIL"


def write_result(out, res):
    tmp = out / "result.tmp"
    tmp.write_text(json.dumps(_sanitise_json(res), indent=1, default=lambda o: o.item()), encoding="utf-8", newline="\n")
    os.replace(tmp, out / "result.json")
    print("verdict", res["verdict"], flush=True)


def load_pins(expected_sha):
    """pins.json, only if its sha256 is the registered one, and naming every input the runner hashes itself."""
    raw = PINS.read_bytes()             # read once: the bytes hashed are the bytes parsed
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise Invalid(f"pins.json sha256 is not the registered {expected_sha}")
    pins = json.loads(raw.decode("utf-8"))
    need = {mc._rel(f) for f in (Path(__file__), S2_REAL, S2_SEEDED, f49.SPLIT, ROOT / STEP1_SIM)}
    if need - set(pins["inputs"]) or not pins.get("image_id"):
        raise Invalid(f"pins.json lacks required entries: {sorted(need - set(pins['inputs'])) or 'image_id'}")
    return pins


def pin_mismatches(pins):
    """Pinned paths that are missing or whose sha256 differs, and the image id if it differs."""
    bad = [p for p, v in pins["inputs"].items()
           if not (ROOT / p).is_file() or manifest.file_sha256(str(ROOT / p)) != v]
    return bad + ([IMAGE] if image_id() != pins["image_id"] else [])


def code_sha():
    """sha256 of every repo module this run imported (the builder, scorer and DRAM chain it actually ran)."""
    files = {Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, "__file__", None)}
    return {mc._rel(f): manifest.file_sha256(str(f)) if f.is_file() else "missing" for f in sorted(files)
            if ROOT in f.parents and ".venv" not in f.parts and "site-packages" not in f.parts}


def image_id():
    r = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def main(mode, out_arg, pins_sha=None):
    cfg = MODES[mode]
    out = Path(out_arg).resolve()
    if mode == "gated" and out != cfg["out"]:
        sys.exit(f"the gated run writes to {cfg['out']}")
    if mode == "gated" and not pins_sha:
        sys.exit("the gated run needs the registered pins.json sha256 (registration.md section 7)")
    if mode == "dry" and ROOT / "gates/f51/dry" not in out.parents:
        sys.exit("a dry run writes under gates/f51/dry/")
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} is not empty: each run gets a new directory (the gated run is once only)")
    t0 = time.time()
    progs, capture = list(cfg["programs"]), cfg["capture"]
    sha, checks, stop = {}, {}, None
    res = {"mode": mode, "programs": progs, "seed": cfg["seed"], "checks": checks}

    def hashed(path):
        sha[mc._rel(path)] = manifest.file_sha256(str(path))
        return path

    out.mkdir(parents=True, exist_ok=True)
    try:    # the attempt marker, taken exclusively before any input is read: a second start, or one after a dead
        os.close(os.open(out / "started", os.O_CREAT | os.O_EXCL | os.O_WRONLY))     # process, is refused
    except FileExistsError:
        sys.exit(f"{out}: another attempt holds this directory")
    try:    # nothing runs between the marker and this handler; a marker without result.json counts as FAIL
        if mode == "gated":
            res["pins_sha256"] = pins_sha
            pins = load_pins(pins_sha)               # kept: the end check compares against this same mapping
            bad = pin_mismatches(pins)
            checks["pinned_at_start"] = not bad
            if bad:
                raise Invalid(f"inputs missing or differing from pins.json: {bad}")
        for f in (Path(__file__), S2_REAL, S2_SEEDED, f49.SPLIT, ROOT / STEP1_SIM):
            hashed(f)
        # 1. pre-seal
        by = json.loads(f49.SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
        trcal = sorted(set(by["train"]) | set(by["cal"]))
        if set(progs) & (set(trcal) | set(by["test"])):
            raise Invalid("a test program is one of G84's programs")
        banks.compute(out / "banks_trcal", trcal)
        checks["trcal_banks_equal_banks_v3"] = f49.replay_equal(out / "banks_trcal", f49.DRY_BANKS, trcal)
        if not checks["trcal_banks_equal_banks_v3"]:
            raise Invalid("train+cal DRAM energies differ from f49/dry/banks-v3")
        ctx = bc.s2_context(hashed)
        checks["plumbing_K"] = all(np.isfinite(v) and v <= PLUMB_K for v in ctx["plumb"].values())
        res["plumbing_K"] = ctx["plumb"]
        g_progs, g_dyn, g_tl, g_split, med = bc.g109_inputs(hashed)
        norm = sorted(by["train"])
        _, g_norm = mc.resolve_split_and_norm(g_progs, mc.spec_v2(str(bc.G109_RUN), "s2"), None)
        checks["norm_is_g84_train"] = sorted(g_norm) == norm
        s2_real, s2_seed = CaseSet.load(str(S2_REAL)), CaseSet.load(str(S2_SEEDED))
        g_dmaps = dmaps_for(F49_GATED_BANKS, g_progs, g_tl, norm, ctx, hashed)
        meta_split = [g_split[p] for p in g_progs for _ in range(mc.SEGS)]
        rs, rr = build_pair(ctx, g_progs, g_dyn, g_tl, med, g_dmaps, mc.SEED, meta_split, "x")
        checks["recipe_reproduces_g109_s2"] = same_arrays(rs, s2_seed)
        checks["recipe_reproduces_f49_s2_real"] = same_arrays(rr, s2_real)
        del rs, rr
        if not all(checks.values()):
            raise Invalid(f"pre-seal check failed: {[k for k, v in checks.items() if not v]}")
        # 2-3. traces and DRAM energies of the test programs
        res["image_id"] = pins["image_id"] if mode == "gated" else image_id()   # launched by id, never by tag
        if not res["image_id"]:
            raise Invalid(f"image {IMAGE} not found")
        tr = traces(out, capture, progs, res["image_id"])
        dram_dir = out / "banks"
        dram_dir.mkdir()
        for p in norm:
            for ext in ("npz", "json"):
                shutil.copy2(hashed(F49_GATED_BANKS / f"{p}.{ext}"), dram_dir / f"{p}.{ext}")   # as the pre-seal rebuild
        model = dramenergy.Model(**json.loads(banks.FIT.read_text(encoding="utf-8"))["model"])
        res["dram"] = fresh_banks(dram_dir, capture, tr, model)
        # 4. paired test sets
        dyn = {p: bc.dyn_mean(capture, p, hashed) for p in progs}
        tl = {p: bc.timeline(capture, p, hashed) for p in progs}
        dmaps = dmaps_for(dram_dir, norm + progs, {**{p: g_tl[p] for p in norm}, **tl}, norm, ctx, hashed)
        core = [d for d in ctx["dies"] if d != "base"]
        checks["real_maps_complete"] = all(p in dmaps and len(dmaps[p]) == mc.SEGS
                                           and all(set(core) <= set(s) and all(np.isfinite(s[d]).all() for d in core)
                                                   for s in dmaps[p]) for p in progs)
        if not checks["real_maps_complete"]:     # make_cases would silently keep a seeded map for a missing program
            raise Invalid("a test program lacks a complete, finite real DRAM map")
        seeded, real = build_pair(ctx, progs, dyn, tl, med, dmaps, cfg["seed"], "test", "unseen-workload")
        for name, cs in (("seeded", seeded), ("real", real)):
            cs.save(out / f"{name}.npz")
            res[f"{name}_sha256"] = cs.sha256()
            groups = set(cs.group.tolist())
            checks[f"{name}_test_set"] = (set(cs.split.tolist()) == {"test"} and groups == set(progs)
                                          and all(int((cs.group == p).sum()) == mc.SEGS for p in progs)
                                          and not groups & set(trcal)
                                          and np.array_equal(cs.sensors, s2_real.sensors) and np.array_equal(cs.R, s2_real.R)
                                          and list(cs.dies) == list(s2_real.dies) and cs.T.shape[1:] == s2_real.T.shape[1:]
                                          and np.isfinite(cs.T).all() and np.isfinite(cs.readings).all())
        checks["paired_noise_streams"] = bool(np.allclose(noise(seeded), noise(real), rtol=0, atol=1e-4))
        if mode == "dry":
            checks["dry_seeded_equals_f46_s2_workload"] = seeded.sha256() == S2_SEEDED_SHA
        if not all(checks.values()):
            raise Invalid(f"test-set check failed: {[k for k, v in checks.items() if not v]}")
        # 5. scoring
        res["arms"] = {"refit": score_arm(s2_real, real), "frozen": score_arm(s2_seed, real),
                       "seeded": score_arm(s2_seed, seeded)}
        res["power_tags"] = power_tags(real, s2_real)
        if mode == "gated":
            res["pins_changed_at_end"] = pin_mismatches(pins)
            checks["pinned_at_end"] = not res["pins_changed_at_end"]
        res["verdict"] = verdict(checks, res["arms"]["refit"])
        if res["verdict"] != "PASS":
            within = [p for p, t in res["power_tags"]["programs"].items() if t["dram_power_range"] == "within"]
            res["coverage_within_range"] = ({d: float(np.mean([res["arms"]["refit"][d]["dwr_pool"]["per_program"][p]
                                                                for p in within])) for d in GATED_DIES}
                                            if within else "unavailable")
    except Invalid as e:
        res["verdict"], res["invalid"] = "INCONCLUSIVE", str(e)
    except (Exception, KeyboardInterrupt, SystemExit) as e:   # a crash or stop after start (incl. F49 helpers'
        res["verdict"], res["failed_control"] = "FAIL", repr(e)  # sys.exit) is a FAIL record, never a re-run
        stop = e if not isinstance(e, Exception) else None
    res["inputs_sha256"] = sha
    try:
        res["code_sha256"] = code_sha()
    except (Exception, KeyboardInterrupt, SystemExit) as e:     # never lets hashing suppress the record; any
        res["code_sha256"] = {"error": repr(e)}                 # error here is a FAIL like any after start
        res["verdict"], res["failed_control"] = "FAIL", repr(e)
        if not isinstance(e, Exception):
            stop = stop or e
    res["wall_s"] = round(time.time() - t0, 1)
    write_result(out, res)
    if stop is not None:
        raise stop


if __name__ == "__main__":
    main(*sys.argv[1:4])
