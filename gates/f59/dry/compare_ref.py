"""F59 dry: the logic die's nominal rise, frontside (G71's PACT fields, G109's S2 capture) vs the BSPDN capture.

Usage (repo root): python gates/f59/dry/compare_ref.py <dry dir>
"""
import os
import sys

import numpy as np


def row(name, a, b):
    return (f"{name}: front peak {a.max():.2f} mean {a.mean():.2f} | BSPDN peak {b.max():.2f} mean {b.mean():.2f} K"
            f" | peak x{b.max() / a.max():.2f}, peak - mean x{(b.max() - b.mean()) / (a.max() - a.mean()):.2f}")


def main(d):
    F = np.load("gates/g71/runs/main/3d_fields.npz")
    R = np.load(os.path.join(d, "op-g71_bs", "ref.npz"))
    for die in ("top", "bot"):
        print(row(f"g71 {die}", F[f"s0_{die}_pact"], R[die]))
    S, B = np.load("gates/g109/runs/op-s2/ref.npz"), np.load(os.path.join(d, "op-s2_bs", "ref.npz"))
    for die in ("base", "d7", "d0"):
        print(row(f"s2 {die}", S[die], B[die]))


if __name__ == "__main__":
    main(sys.argv[1])
