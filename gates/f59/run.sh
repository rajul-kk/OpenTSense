#!/bin/bash
# F59 gated run, image side (registration.md): every arm's PACT capture of the g71 / s2 BSPDN variants into <out>/ops,
# then 3D-ICE against the gated g71 capture (<out>/ops/ice_check.json). The host side follows: python gates/f59/run.py <out>.
# Usage (host, repo root, holding a heavy slot): bash gates/f59/run.sh <out dir>
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=$1; IMG=sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8
case $OUT in /*|[A-Za-z]:*|*..*) echo "give the output as a path inside the repo, e.g. gates/f59/runs/main"; exit 2;; esac
mkdir -p "$(dirname "$OUT/ops")"
mkdir "$OUT/ops" || { echo "$OUT/ops exists: one attempt per directory"; exit 1; }   # exclusive
REPO=$(pwd -W 2>/dev/null || pwd)
dk() { MSYS_NO_PATHCONV=1 docker run --rm --memory 2g -v "$REPO:/work" -w /work -e PYTHONPATH=/work "$IMG" "$@"; }
for ARM in "" k_bspdn=3 k_bspdn=30 carrier_um=50; do
  dk python gates/f59/variant.py "$OUT/ops" g71 s2 $ARM 2>&1 | tee -a "$OUT/capture.log"
done
dk python gates/f59/dry/ice_check.py "$OUT/ops" 2>&1 | tee "$OUT/ice_check.log"
