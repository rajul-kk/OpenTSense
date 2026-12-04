#!/bin/bash
# F52 dry, step 1: OpenSTA power at TT (control), SS and FF on 2 train programs x 2 windows of G109's TT run.
# The TT control must reproduce G109's power file for the same window exactly (same script, image, layout, VCD).
# Usage (host, from the repo root, under a heavy slot): bash gates/f52/dry/corners.sh <out dir>
set -uo pipefail
cd "$(dirname "$0")/../../.."
OUT=$1; mkdir -p "$OUT"
set -a; . docker/versions.env; set +a
RUN=gates/g81b/runs/g109-ibex-tt
REPO=$(pwd -W 2>/dev/null || pwd); B=$(cd ../../_build/g99/asap7-ibex-1400 && pwd -W 2>/dev/null || pwd)
L=/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
MSYS_NO_PATHCONV=1 docker run --rm "$ORFS_IMAGE" bash -c "ls $L | grep -E 'RVT_(TT|SS|FF)' | sort; sha256sum $L/*RVT_SS* $L/*RVT_FF* $L/*RVT_TT*" > "$OUT/libs.txt" 2>&1
docker image inspect "$ORFS_IMAGE" --format '{{.Id}}' > "$OUT/image.txt"
t0=$(date +%s)
for pw in crc32/w005 crc32/w015 nettle-aes/w005 nettle-aes/w015; do
  p=${pw%/*}; w=${pw#*/}
  for c in TT SS FF; do
    MSYS_NO_PATHCONV=1 docker run --rm -v "$REPO:/work" -v "$B:/build/asap7-ibex:ro" -w /work \
      -e RES=/build/asap7-ibex/results/asap7/ibex/base -e CORNER=$c -e VTS=RVT -e VCD=/work/$RUN/$p/$w.vcd -e VCD_SCOPE=tb/dut \
      "$ORFS_IMAGE" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /work/opentsense/power/vcd_power.tcl \
      > "$OUT/${p}_${w}_$c.txt" 2>&1
    echo "$p $w $c rc=$? $(grep -m1 '^Total' "$OUT/${p}_${w}_$c.txt")"
  done
done
echo "{\"wall_s\": $(( $(date +%s)-t0 ))}" > "$OUT/timing.json"
