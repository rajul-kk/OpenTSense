"""F59: the backside-power (BSPDN) version of a benchmark stack's logic die, and its PACT operator capture.

    transform(stack, die, **p) -> Stack     the logic die thinned, frontside up, backside PDN under it
    build(name, **p) -> (Stack, P_nom)      'g71' (G71's yaml, bot die) or 's2' (G93's S2, base die)
    capture(name, out)                      PACT matrix in capture_op.py's layout (pact.A.npz, ref.npz, meta.json)

The die keeps its name, its regions (S2's die sits in air under the lid) and its source power. From the 3D partner
(above) downwards: the die's frontside BEOL if the stack has one (S2: G93's; G71 has none), an optional carrier
(silicon on an oxide bond, a reported arm), the device silicon (SI_UM, source SRC_UM on its top face) and the
backside PDN (BSPDN_UM, isotropic K_BSPDN). The bulk silicon is removed: the partner die is the carrier.
Every value is ASSUMED (draft.md): imec-style BSPDN thins to sub-micron silicon; K_BSPDN is G60's.

Usage (OpenTSense image, repo root): python gates/f59/variant.py <out root> g71 s2 [k_bspdn=10 carrier_um=0]
"""
import dataclasses
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.g93 import stacks  # noqa: E402
from opentsense import manifest  # noqa: E402
from opentsense.stack import model  # noqa: E402

G71_YAML = os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml")
G71_MAPS = os.path.join(ROOT, "gates", "g71", "inputs", "maps.npz")
LOGIC = {"g71": "bot", "s2": "base"}
DEFAULTS = dict(si_um=1.0, src_um=0.5, bspdn_um=3.0, k_bspdn=10.0, cv_bspdn=3.0e6, carrier_um=0.0, oxide_um=1.0)
OXIDE = model.Material(1.4, 1.6e6)          # bond oxide, as G93's oxide bond


def _like(layer, name, material, thickness_um):
    """A plain layer over `layer`'s footprint: its silicon regions take `material`, the rest keeps theirs."""
    regions = [model.Region(material if r.material == "silicon" else r.material, r.rect_um) for r in layer.regions]
    return model.Layer(name, layer.material if regions else material, thickness_um, regions=regions)


def transform(st, die, **p):
    p = {**DEFAULTS, **p}
    model._known("F59 parameters", p, set(DEFAULTS))
    group = [k for k, l in enumerate(st.layers) if l.name in (die, f"{die}_beol")]
    d = next(l for l in st.layers if l.name == die)
    beol = next((l for l in st.layers if l.name == f"{die}_beol"), None)
    rest = [l for k, l in enumerate(st.layers) if k not in group]
    at = min(group)                                       # every layer above the die (and its BEOL) stays in place
    new = []
    if p["carrier_um"] > 0:
        new += [_like(d, f"{die}_carrier", "silicon", p["carrier_um"]), _like(d, f"{die}_bond_ox", "oxide", p["oxide_um"])]
    if beol is not None:
        new.append(beol)
    new.append(dataclasses.replace(d, thickness_um=p["si_um"], source_um=p["src_um"], source_side="top", n_sub=1))
    new.append(_like(d, f"{die}_bspdn", "bspdn", p["bspdn_um"]))
    mats = {**st.materials, "bspdn": model.Material(p["k_bspdn"], p["cv_bspdn"]), "oxide": st.materials.get("oxide", OXIDE)}
    return dataclasses.replace(st, layers=rest[:at] + new + rest[at:], materials=mats).validate()


def op_dir(root, name, **p):
    """The arm's capture directory: op-<stack>_bs plus each non-default parameter (one name per arm)."""
    return os.path.join(root, f"op-{name}_bs" + "".join(f"_{k}{v:g}" for k, v in sorted(p.items())))


def build(name, **p):
    if name == "g71":
        Z = np.load(G71_MAPS)                              # G71's seed-0 maps: G84's plumbing check power
        return transform(model.load(G71_YAML), "bot", **p), {"top": Z["tpu_s0"], "bot": Z["cpu_s0"]}
    st, P = stacks.build(name, 500.0)
    return transform(st, LOGIC[name], **p), P


def capture(name, out, **p):
    from opentsense.thermal import run
    st, P = build(name, **p)
    if name != "g71":                                      # G93 stacks are captured at G109's linearisation point
        st = run.stack_at(st, {l.name: stacks.LEAK_T_REF_K for l in st.layers})
    os.makedirs(out, exist_ok=True)
    T, src = run.run_pact(st, P, out, capture=True, return_src=True)
    ref = os.path.join(out, "ref.npz")
    np.savez_compressed(ref, **{d: T[d] - st.ambient_K for d in T})
    meta = {"stack": name, "variant": "bspdn", "params": {**DEFAULTS, **p}, "stack_id": st.name, "cell_um": st.size_um[0] / st.grid[0],
            "grid": list(st.grid), "src": src, "layers": [(l.name, l.material, l.thickness_um) for l in st.layers],
            "pact_A_sha256": manifest.file_sha256(os.path.join(out, "pact.A.npz")), "ref_sha256": manifest.file_sha256(ref)}
    manifest.write_json(meta, os.path.join(out, "meta.json"))
    return meta


if __name__ == "__main__":
    root, args = sys.argv[1], sys.argv[2:]
    kw = {a.split("=")[0]: float(a.split("=")[1]) for a in args if "=" in a}
    for n in (a for a in args if "=" not in a):
        m = capture(n, op_dir(root, n, **kw), **kw)
        print(n, m["pact_A_sha256"][:12], m["grid"], [x[0] for x in m["layers"]], flush=True)
