#!/bin/bash
# F69b / F70: ice.py in opentsense:g94b (3D-ICE). Usage (host, repo root): bash gates/f69/dry/ice.sh <arms> [split]
set -uo pipefail
cd "$(dirname "$0")/../../.."
MSYS_NO_PATHCONV=1 docker run --rm --name f69-ice --memory 1.5g --memory-swap 1.5g -v "$(pwd -W):/work" -w /work \
  -e PYTHONPATH=/work -e OTS_IMAGE=opentsense:g94b opentsense:g94b \
  python gates/f69/dry/ice.py "$@"
