"""Freeze F51's gated inputs into gates/f51/pins.json from a clean dry record (run.py dry mode).

pins.inputs, all as sha256 of this working copy:
- every input the dry record hashed, except its own outputs (gates/f51/dry/...) and F46's capture (the dry's programs);
- every repo module the run imported (the record's `code_sha256`: builder, scorer, DRAM chain), unchanged since;
- the pre-seal references the F49 helpers read without hashing: F49's banks-v3, G81f's energy fit and per-program
  reference arrays, G81e's train+cal request traces, G109's TT timelines, G81b's cycle-count record, S2's base-die floorplan;
  (checked against the fingerprints the dry's replay saved in banks_trcal/<p>.json);
- the gated capture's files for the BEEBS roster (windows, one power report per listed window, timeline, run log, hex).
pins.image_id: the simulator image's id the dry ran (run.py launches the gated traces by it). run.py checks all of it
at start and end, after checking pins.json's own sha256 against the registered one.
Usage (opentsense/): python gates/f51/dry/make_pins.py gates/f51/dry/runcheck-v9
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.f49 import run as f49  # noqa: E402
from gates.f49.dry import banks  # noqa: E402
from gates.f51 import run as f51  # noqa: E402
from opentsense import manifest  # noqa: E402


def rel(f):
    return Path(f).resolve().relative_to(ROOT).as_posix()


def gated_capture(cap, progs):
    files = [cap / "windows" / f"{p}.txt" for p in progs] + [cap / "sw" / f"{p}.hex" for p in progs]
    for p in progs:
        files += [cap / p / "run.log", cap / p / "timeline.csv", *sorted((cap / p / "power").glob("w*.txt"))]
    return files


DRY_CHECKS = {"trcal_banks_equal_banks_v3", "plumbing_K", "norm_is_g84_train", "recipe_reproduces_g109_s2",
              "recipe_reproduces_f49_s2_real", "real_maps_complete", "seeded_test_set", "real_test_set",
              "paired_noise_streams", "dry_seeded_equals_f46_s2_workload"}


def trcal_programs():
    by = json.loads(f49.SPLIT.read_text(encoding="utf-8"))["programs_by_split"]
    return sorted(set(by["train"]) | set(by["cal"]))


def preseal_refs():
    trcal = trcal_programs()
    return ([f49.DRY_BANKS / f"{p}.{ext}" for p in trcal for ext in ("npz", "json")] + [banks.FIT, banks.REF]
            + [ROOT / "configs/floorplans/hbm3_base.yaml"]          # S2's base die plan (stacks.plan, via s2_context)
            + [banks.G81F / f"{p}_H1.npz" for p in trcal] + [banks.STEP1 / p / "req.txt.gz" for p in trcal]
            + [banks.TT / p / "timeline.csv" for p in trcal])


def replay_fingerprints(rec):
    """{path: sha256} the dry's pre-seal replay recorded for the files it read (banks_trcal/<p>.json `inputs`)."""
    shared = {rel(banks.FIT), rel(banks.REF), rel(ROOT / "gates/f49/dry/banks.py")} \
        | {f"opentsense/power/{m}.py" for m in ("cache", "dramctl", "dramenergy")}
    got = {}
    for p in trcal_programs():
        ins = json.loads((ROOT / rec / "banks_trcal" / f"{p}.json").read_text(encoding="utf-8"))["inputs"]
        named = {"trace": banks.STEP1 / p / "req.txt.gz", "timeline": banks.TT / p / "timeline.csv",
                 "g81f_ref": banks.G81F / f"{p}_H1.npz"}
        if set(ins) != shared | set(named):
            raise SystemExit(f"{p}: the dry replay's fingerprints are incomplete or unexpected: {sorted(ins)}")
        for k, v in ins.items():        # a shared input must carry one digest across all 16 replays
            k = rel(named[k]) if k in named else k
            if got.setdefault(k, v) != v:
                raise SystemExit(f"{k}: the dry replays recorded conflicting digests")
        # the comparison file the pre-seal check read is the replay's own output, byte for byte
        ref, own = f49.DRY_BANKS / f"{p}.npz", ROOT / rec / "banks_trcal" / f"{p}.npz"
        if manifest.file_sha256(str(ref)) != manifest.file_sha256(str(own)):
            raise SystemExit(f"{rel(ref)} differs from the dry replay's {rel(own)}")
    return got


def main(rec):
    res = json.loads((ROOT / rec / "result.json").read_text(encoding="utf-8"))
    if res["mode"] != "dry" or res["verdict"] == "INCONCLUSIVE" or "failed_control" in res \
            or set(res["checks"]) != DRY_CHECKS or not all(v is True for v in res["checks"].values()):
        raise SystemExit("not a clean dry record (all of DRY_CHECKS, each True)")
    src = {**res["inputs_sha256"], **res["code_sha256"]}
    keep = {p: v for p, v in src.items() if not p.startswith(("gates/f51/dry/", "gates/f46/capture/"))}
    stale = sorted(p for p, v in keep.items() if manifest.file_sha256(str(ROOT / p)) != v)
    if stale:
        raise SystemExit(f"files changed since the dry record: {stale}")
    cfg = f51.MODES["gated"]
    n_power = {}
    for p in cfg["programs"]:       # one power report per window the capture lists, no more, no fewer
        n = len((cfg["capture"] / "windows" / f"{p}.txt").read_text(encoding="utf-8").split())
        want = {f"w{i:03d}.txt" for i in range(n)}
        if n == 0 or {f.name for f in (cfg["capture"] / p / "power").glob("w*.txt")} != want:
            raise SystemExit(f"{p}: power reports do not match its {n} listed windows")
        n_power[p] = n
    extra = preseal_refs() + gated_capture(cfg["capture"], cfg["programs"])
    missing = [rel(f) for f in extra if not Path(f).is_file()]
    if missing:
        raise SystemExit(f"missing inputs: {missing}")
    drift = sorted(k for k, v in replay_fingerprints(rec).items() if manifest.file_sha256(str(ROOT / k)) != v)
    if drift:
        raise SystemExit(f"pre-seal references changed since the dry replay: {drift}")
    image = f51.image_id()
    if not image or image != res.get("image_id"):
        raise SystemExit(f"image {f51.IMAGE} is {image}, the dry ran {res.get('image_id')}")
    # The gated run reads this working copy, so the pins are its bytes. Unlike F55's, they are not checked for CRLF
    # (gates/g84/dry/cases.json is CRLF here, LF in git): a fresh clone would fail the pins, by design.
    inputs = {**keep, **{rel(f): manifest.file_sha256(str(f)) for f in extra}}
    pins = {"from_record": rec, "image": f51.IMAGE, "image_id": image, "gated_power_windows": n_power,
            "inputs": dict(sorted(inputs.items()))}
    f51.PINS.write_text(json.dumps(pins, indent=1), encoding="utf-8", newline="\n")
    print(rel(f51.PINS), len(pins["inputs"]), "inputs; power windows", n_power)


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
