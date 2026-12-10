"""Write a face-to-face two-die stack YAML from a few flags; the defaults give G71's 3D stack (g71_3d.yaml).

CLI: python -m opentsense.stack.gen <out.yaml> [--name g71_3d] [--size-um 3000] [--grid 60] [--htc 5e4]
                                    [--top-um 50] [--bot-um 100] [--bond-um 20] [--bond-k 1.5] [--k-T-exp X]
"""
import argparse

import yaml

MATERIALS = {"silicon": {"k": 130, "cv": 1.63566e6}, "tim": {"k": 4.0, "cv": 2.0e6},
             "copper": {"k": 400, "cv": 3.45e6}, "bond": {"k": 1.5, "cv": 2.0e6}}


def stack_dict(name="g71_3d", size_um=3000, grid=60, htc=5.0e4, top_um=50, bot_um=100, bond_um=20, bond_k=1.5,
               k_T_exp=None):
    """The stack as the dict model.load reads: copper spreader, TIM, top die, bond, buried bottom die."""
    mats = {m: dict(v) for m, v in MATERIALS.items()}
    mats["bond"]["k"] = bond_k
    if k_T_exp is not None:
        mats["silicon"]["k_T_exp"] = k_T_exp
    return {"name": name, "size_um": [size_um, size_um], "grid": [grid, grid], "ambient_K": 300,
            "heat_sink": {"htc": htc}, "materials": mats,
            "layers": [{"name": "spreader", "material": "copper", "thickness_um": 500, "n_sub": 10},
                       {"name": "tim", "material": "tim", "thickness_um": 25, "n_sub": 3},
                       {"name": "top", "die": True, "material": "silicon", "thickness_um": top_um, "source_um": 2,
                        "n_sub": 6},
                       {"name": "bond", "material": "bond", "thickness_um": bond_um, "n_sub": 3},
                       {"name": "bot", "die": True, "material": "silicon", "thickness_um": bot_um, "source_um": 2,
                        "source_side": "top", "n_sub": 8}]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out")
    for flag, default in (("--name", "g71_3d"), ("--size-um", 3000.0), ("--grid", 60), ("--htc", 5.0e4),
                          ("--top-um", 50.0), ("--bot-um", 100.0), ("--bond-um", 20.0), ("--bond-k", 1.5)):
        ap.add_argument(flag, type=type(default), default=default)
    ap.add_argument("--k-T-exp", type=float, default=None)
    a = vars(ap.parse_args(argv))
    with open(a.pop("out"), "w", encoding="utf-8") as fh:
        yaml.safe_dump(stack_dict(**a), fh, sort_keys=False)


if __name__ == "__main__":
    main()
