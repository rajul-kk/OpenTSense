#!/bin/bash
# F50 part (b): G99's ibex flow (ASAP7 TT libraries, CORNER=TC, 1,400 ps) with Yosys clock-gate inference on.
# Runs inside the pinned ORFS image, started by launch.sh; /work = _build/f50, holding this script and
# opentsense/power/extract.tcl. Every exit writes one row to /work/summary.txt.
# INFER_CLKGATES=1 with no POS_CLKGATE_AND_PORTS lets Yosys pick the ICG from the Liberty files (clockgate -liberty),
# which ties SE low; ORFS passes no -dont_use to that pass, so ASAP7's DONT_USE_CELLS (ICG*) only stops later stages
# from adding or resizing ICGs, not the inferred ones (synth.tcl, synth_preamble.tcl in the image).
# usage: flow.sh <synth|all> <clk_period_ps>
S=${1:-}; P=${2:-}; start=$(date +%s); rc=-1; rc2=-1; mid=$start
row() { echo "ibex-icg $S $P flow_rc=$rc extract_rc=$rc2 flow_s=$((mid-start)) total_s=$(( $(date +%s)-start )) $1" >> /work/summary.txt; }
case $S in synth) T=synth ;; all) T="" ;; *) row "bad-stage"; exit 2 ;; esac
[[ $P =~ ^[1-9][0-9]*$ ]] || { row "bad-period"; exit 2; }
W=/work/asap7-ibex-$P-icg; mkdir -p $W
source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1; cd /OpenROAD-flow-scripts/flow
sed "s/^set clk_period .*/set clk_period $P/" designs/asap7/ibex/constraint.sdc > /tmp/f50.sdc
grep -q "^set clk_period $P\$" /tmp/f50.sdc || { row "clock-not-set"; exit 2; }
cmp -s /tmp/f50.sdc $W/constraint.sdc || cp /tmp/f50.sdc $W/constraint.sdc
ARGS="WORK_HOME=$W DESIGN_CONFIG=./designs/asap7/ibex/config.mk CORNER=TC SDC_FILE=$W/constraint.sdc INFER_CLKGATES=1"
timeout 14400 make $ARGS $T >> $W/flow.log 2>&1; rc=$?; mid=$(date +%s)
if [ $rc -eq 0 ] && [ $S = all ]; then OUT_DIR=$W make $ARGS RUN_SCRIPT=/work/extract.tcl run > $W/extract.log 2>&1; rc2=$?; fi
row ""
exit $(( rc != 0 || rc2 > 0 ))  # rc2=-1: extract not run (synth stage)
