"""Build G109 sensor-variant case sets (layouts and G106 circuit profiles) from the frozen gated parents."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.g93 import stacks
from gates.g104.dry import sites as g104_sites
from gates.g106 import run as g106_run
from opentsense import manifest
from opentsense.bench import readings
from opentsense.bench.cases import CaseSet
from opentsense.estimate import placement, sensor, sensor_circuit

STACKS = ("g71", "s2", "s4")
NOISE_K, CHIP_SEED, SALT = 0.1, 1, 109
SKIPPED_PROFILES = ("asap7_ring/core_g97", "asap7_ring/core_scaled")
CIRCUIT_SPECS = (
    ("asap7_ring", "asap7_ring"),
    ("ihp_ring", "ihp_ring"),
    ("ihp_dvbe", "ihp_dvbe_1pt"),
    ("ihp_dvbe", "ihp_dvbe_2pt"),
)
OUT_DIR = ROOT / "gates/g109/runs/amend"


def variant_seed(stack, name, salt=SALT):
    """Deterministic uint64 seed per (stack, variant, salt)."""
    return int.from_bytes(hashlib.sha256(f"{salt}:{stack}:{name}".encode()).digest()[:8], "little")


def uniform_sites(cs, m_per_die):
    """Uniform sensor grid per die, matching make_cases.py's placement."""
    D, ny, nx = cs.T.shape[1:]
    pts = [divmod(int(s), nx) for s in placement.uniform_grid((ny, nx), m_per_die, offset=0.5)]
    return np.array([(d, r, c) for d in range(D) for r, c in pts], dtype=int)


def nobur_sites(cs, m_per_die=8):
    """Uniform sites restricted to non-buried dies."""
    s = uniform_sites(cs, m_per_die)
    return s[~cs.buried[s[:, 0]]]


def keepout_sites(cs, m_per_die=8):
    """G104 outside/uniform layout on g71 (8 per die outside act3 + KEEP=2)."""
    D, ny, nx = cs.T.shape[1:]
    pts = g104_sites.grid_in((ny, nx), m_per_die, g104_sites.allowed_outside((ny, nx)))
    return np.array([(d, *divmod(int(s), nx)) for d in range(D) for s in pts], dtype=int)


def ideal_variant(cs, sensors, seed):
    """Sample cs.T at `sensors` with i.i.d. N(0, NOISE_K^2) noise."""
    s = np.asarray(sensors, int)
    y = cs.T[:, s[:, 0], s[:, 1], s[:, 2]].astype(np.float64) + np.random.default_rng(seed).normal(0.0, NOISE_K, (cs.N, len(s)))
    return CaseSet({**cs.a, "sensors": s, "readings": y, "noise_K": NOISE_K})


def _s4_ref_T(sensors):
    """Nominal S4 temperatures (K) at die-local sensors from op-s4/ref.npz (never reads s4.npz cases)."""
    meta = json.loads((ROOT / "gates/g109/runs/op-s4/meta.json").read_text(encoding="utf-8"))
    st, P_nom = stacks.build("s4", meta["cell_um"])
    j0, j1, i0, i1 = st.cells(stacks.powered(st, st.dies[0], P_nom)[0])
    with np.load(ROOT / "gates/g109/runs/op-s4/ref.npz") as z:
        ref = np.stack([z[d.name][i0:i1, j0:j1] for d in st.dies])
    return ref[sensors[:, 0], sensors[:, 1], sensors[:, 2]].astype(np.float64) + st.ambient_K


def circuit_variant(cs, stack, gen, profile, chip_seed=CHIP_SEED, salt=SALT):
    """Read `cs` with one G106 CircuitProfile chip, handling G93 stacks without YAMLs or train cases."""
    if stack == "g71":
        return readings.read_circuit(cs, gen, profile, chip_seed, salt)
    # shortcut: readings.ambient_K requires a YAML stack file and read_circuit uses cs.idx('train'), which is empty on S4.
    rng = sensor.chip_rng(gen, chip_seed, salt)
    corner = sensor_circuit.draw_corner(rng)
    s, ambient = cs.sensors, 300.0
    T = cs.T[:, s[:, 0], s[:, 1], s[:, 2]].astype(np.float64) + ambient
    y = sensor_circuit.read(profile, corner, T, rng) - ambient
    tr = cs.idx("train")
    T_ref = T[tr] if len(tr) else _s4_ref_T(s)
    return CaseSet({**cs.a, "readings": y, "noise_K": profile.total_sigma(T_ref)}), corner


def non_sensor_identical(parent, child):
    """True iff every array other than sensors, readings, and noise_K is byte-identical."""
    skip = {"sensors", "readings", "noise_K"}
    if set(parent.a) != set(child.a):
        return False
    return all(parent.a[k].dtype == child.a[k].dtype and np.array_equal(parent.a[k], child.a[k]) for k in parent.a if k not in skip)


def main():
    """Build all sensor-variant case sets for g71, s2, and s4 and write variants.json."""
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    profs = g106_run.profiles()
    records, u8_match = {}, {}

    for stack in STACKS:
        parent = CaseSet.load(ROOT / f"gates/g109/runs/gated/{stack}.npz")
        psha = parent.sha256()
        u8 = uniform_sites(parent, 8)
        u8_match[stack] = bool(np.array_equal(u8, parent.sensors))
        if not u8_match[stack]:
            raise RuntimeError(f"{stack}: u8 sensors do not match parent sensors")

        layouts = [("u4", uniform_sites(parent, 4)), ("u8", u8), ("u16", uniform_sites(parent, 16)), ("nobur8", nobur_sites(parent))]
        if stack == "g71":
            layouts.append(("keepout8", keepout_sites(parent)))

        for vname, s in layouts:
            seed = variant_seed(stack, vname)
            child = ideal_variant(parent, s, seed)
            ok = non_sensor_identical(parent, child)
            if not ok:
                raise RuntimeError(f"{stack}_{vname}: non-sensor arrays differ from parent")
            fname = f"{stack}_{vname}.npz"
            child.save(OUT_DIR / fname)
            records[fname] = {
                "stack": stack, "variant": vname, "sha256": child.sha256(), "parent_sha256": psha,
                "sensors": len(child.sensors), "noise_K": float(child.noise_K),
                "seed": seed, "salt": SALT, "profile": None, "corner": None,
                "non_sensor_arrays_identical": ok,
            }

        for gen, pname in CIRCUIT_SPECS:
            vname = f"p_{pname}"
            child, corner = circuit_variant(parent, stack, gen, profs[pname])
            ok = non_sensor_identical(parent, child)
            if not ok:
                raise RuntimeError(f"{stack}_{vname}: non-sensor arrays differ from parent")
            fname = f"{stack}_{vname}.npz"
            child.save(OUT_DIR / fname)
            records[fname] = {
                "stack": stack, "variant": vname, "sha256": child.sha256(), "parent_sha256": psha,
                "sensors": len(child.sensors), "noise_K": float(child.noise_K),
                "seed": CHIP_SEED, "salt": SALT, "profile": pname, "corner": corner,
                "non_sensor_arrays_identical": ok,
            }
        print(f"{stack}: u8_eq_parent={u8_match[stack]} variants={len(layouts) + len(CIRCUIT_SPECS)}", flush=True)

    tracked = [
        "gates/g109/variants.py", "opentsense/bench/readings.py", "opentsense/estimate/sensor_circuit.py",
        "gates/g104/dry/sites.py", "gates/g106/run.py", "gates/g106/dry/derive.json",
        "gates/g109/runs/gated/g71.npz", "gates/g109/runs/gated/s2.npz", "gates/g109/runs/gated/s4.npz",
        "gates/g109/runs/op-s4/meta.json", "gates/g109/runs/op-s4/ref.npz",
    ]
    summary = {
        "u8_matches_parent": u8_match,
        "skipped_profiles": list(SKIPPED_PROFILES),
        "variants": records,
        "inputs_sha256": {p: manifest.file_sha256(str(ROOT / p)) for p in sorted(tracked)},
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_GB": round(psutil.Process(os.getpid()).memory_info().peak_wset / 1e9, 3),
    }
    with open(OUT_DIR / "variants.json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(summary, fh, indent=1, allow_nan=False)
        fh.write("\n")
    print(f"wrote {len(records)} variants in {summary['wall_s']} s, peak_rss_GB={summary['peak_rss_GB']}", flush=True)


if __name__ == "__main__":
    main()
