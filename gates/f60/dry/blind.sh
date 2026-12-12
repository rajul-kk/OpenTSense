#!/bin/bash
# F60 dry check (an independent): does PDNSim use the scaled metal and via resistances? Ibex at default activity (G97's
# dry case, not a gated window): K_LOW 1 and 10 with both, metals only, vias only.
set -euo pipefail
cd "$(dirname "$0")/../../.."
for only in both metal via; do bash gates/f60/run.sh gates/f60/dry/blind_$only ibex "1 10" def $only; done
