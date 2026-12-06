#!/bin/bash
# F60: G97's PDNSim static IR with scaled PDN resistance. Usage (host, repo root, heavy slot 2 GB):
#   bash gates/f60/run.sh <out dir> <ibex|tpu> "<K_LOW list>" "<windows>" [both|metal|via]
# K_MID = sqrt(K_LOW). Each factor writes <out>/<design>/k<K_LOW>/<window>/ as G97's run dirs. Window "def" is the
# default activity (no VCD; the dry check). An existing output directory stops the run (nothing is deleted).
set -euo pipefail
cd "$(dirname "$0")/../.."
O=$1; D=$2; KS=$3; WINS=$4; ONLY=${5:-both}
set -a; . docker/versions.env; set +a
case $D in ibex) TAG=ibex-1400; VTS=RVT ;; tpu) TAG=tpu-800; VTS="RVT LVT SLVT" ;; *) exit 2 ;; esac
L=../../_build/g99/asap7-$TAG; [ -f "$L/results/asap7/$D/base/6_final.odb" ] || { echo "no layout $L"; exit 2; }
REPO=$(pwd -W); LH=$(cd "$L" && pwd -W)
OR=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
for k in $KS; do for w in $WINS; do                  # every input and output checked before anything runs
  [ "$w" = def ] || [ -f "gates/g100/runs/$TAG/sim/$D/$w.vcd" ] || { echo "no VCD for $w"; exit 2; }
  [ ! -e "$O/$D/k$k/$w" ] || { echo "$O/$D/k$k/$w exists; not overwritten"; exit 2; }
done; done
for k in $KS; do
  km=$(python -c "import math;print(math.sqrt($k))")
  for w in $WINS; do
    t0=$(date +%s); d=$O/$D/k$k/$w; mkdir -p "$d"
    if [ "$w" = def ]; then V=none; VH=; else V=/work/gates/g100/runs/$TAG/sim/$D/$w.vcd; VH=${V#/work/}; fi
    # what this simulation reads, hashed before it runs (evaluate.py checks it against the files it scores with)
    sha256sum gates/f60/ir_scaled.tcl gates/f60/run.sh gates/g96/dry/load_routed.tcl docker/versions.env \
      "$L"/results/asap7/$D/base/6_final.{odb,sdc,spef} $VH > "$d/inputs.sha256"
    MSYS_NO_PATHCONV=1 docker run --rm --memory 2g --memory-swap 2g -v "$REPO:/work" -v "$LH:/build:ro" -w /work \
      -e RES=/build/results/asap7/$D/base -e CORNER=TT -e VTS="$VTS" -e VCD=$V -e VCD_SCOPE=tb/dut -e OUT=/work/$d \
      -e SOURCES="FULL BUMPS" -e K_LOW=$k -e K_MID=$km -e ONLY=$ONLY \
      "$ORFS_IMAGE" $OR -no_init -exit /work/gates/f60/ir_scaled.tcl > "$d/ir.log" 2>&1 || { echo "$d failed"; exit 1; }
    echo "$D k$k $w done $(( $(date +%s)-t0 )) s"
  done
done
