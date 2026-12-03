"""F45 dry-only development worlds: interior off-grid (R'', HTC) points, disjoint from the held-out worlds' values."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gates.f45 import worlds

DEV = {"dev_r7.5_h1.15": (7.5, 1.15), "dev_r1.8_h0.9": (1.8, 0.9), "dev_r0.45_h0.75": (0.45, 0.75)}
assert not {v for p in DEV.values() for v in p} & {v for p in worlds.HELD_OUT.values() for v in p}
worlds.WORLDS.update(DEV)

if __name__ == "__main__":
    worlds.main([sys.argv[1], *DEV])
