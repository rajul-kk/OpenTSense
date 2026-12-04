#!/bin/bash
# F52 dry, step 2: worst slack at TT/SS/FF (heavy slot). Usage: bash gates/f52/dry/slack.sh <out dir>
set -uo pipefail
cd "$(dirname "$0")/../../.."
OUT=$1; mkdir -p "$OUT"
set -a; . docker/versions.env; set +a
REPO=$(pwd -W 2>/dev/null || pwd); B=$(cd ../../_build/g99/asap7-ibex-1400 && pwd -W 2>/dev/null || pwd)
for c in TT SS FF; do
  MSYS_NO_PATHCONV=1 docker run --rm -v "$REPO:/work" -v "$B:/build/asap7-ibex:ro" -w /work \
    -e RES=/build/asap7-ibex/results/asap7/ibex/base -e CORNER=$c -e VTS=RVT \
    "$ORFS_IMAGE" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /work/gates/f52/dry/slack.tcl \
    > "$OUT/slack_$c.txt" 2>&1
  echo "$c rc=$? $(grep -E '^(wns|tns)' "$OUT/slack_$c.txt" | tr '\n' ' ')"
done
