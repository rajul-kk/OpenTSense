#!/bin/sh
# F55 dry: access counts for G75's five cva6 windows (G52 vcd_ic: gate-level Icarus, cycles 1500-2500). Repo root.
set -eu
mkdir -p gates/f55/dry/out
for k in 0 1 2 3 4; do
  python gates/f55/dry/counts.py ../../_build/g52/sim/vcd_ic/w$k.vcd gates/f55/dry/out/counts_k$k.json
  echo "k$k done $(date +%T)"
done
