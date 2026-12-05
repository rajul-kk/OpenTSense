#!/bin/bash
# F50b control: the testbench copy in gates/f50/real/tb (reset starts high and falls at 0.1 ns) must be neutral on
# G109's ungated TT netlist: crc32 and idle reproduce G109's RESULT lines and activity timelines byte for byte.
# No power, no test programs. Usage (host, from opentsense/): bash gates/f50/real/control_tb.sh <out dir>
set -uo pipefail
cd "$(dirname "$0")/../../.."
O=$1; G=gates/g81b/runs/g109-ibex-tt; SRC=gates/g100/runs/ibex-1400
REPO=$(pwd -W 2>/dev/null || pwd)
dk() { MSYS_NO_PATHCONV=1 docker run --rm -v "$REPO:/work" -w /work "$@"; }
[ ! -e $O ] || { echo "$O exists; the control needs a fresh directory (no reused build or outputs)"; exit 1; }
mkdir -p $O
dk -e G81B_SRC=$SRC -e G81B_TB=gates/f50/real/tb opentsense:g93a bash gates/g81b/build_sim.sh $O/sim > $O/sim_build.log 2>&1 \
  || { echo "sim build failed"; tail $O/sim_build.log; exit 1; }
cmp -s $O/sim/netlist.v $G/sim/netlist.v || { echo "netlist differs from G109's"; exit 1; }
rc=0
for p in crc32 idle; do
  dk -w /work/$O opentsense:g93a bash -c "mkdir -p $p && cd $p && /work/$O/sim/obj/simv +hex=/work/$G/sw/$p.hex +max=6000000 \
    +windows=/work/$G/windows/$p.txt +win_len=1000 +vcd_prefix=raw_ > run.log 2>&1; s=\$?; rm -f raw_*.vcd; exit \$s" \
    || { echo "$p sim failed"; rc=1; continue; }
  a=$(grep -h RESULT $G/$p/run.log); b=$(grep -h RESULT $O/$p/run.log)
  # Amended 28 Nov 2026: the reset edge changes toggles inside the reset cycles (timeline row 0, cycles 0-1000: -56/+5
  # of ~1.4 M), before every power window (the first starts at cycle 10,000). So every row except row 0 (end cycle 1000),
  # including the final partial row (negative cycle), must be byte-identical; a row-0 difference is reported, not failed.
  t=same; cmp -s <(awk -F, '$1!=1000' $G/$p/timeline.csv) <(awk -F, '$1!=1000' $O/$p/timeline.csv) || { t=DIFFERS; rc=1; }
  cmp -s <(head -1 $G/$p/timeline.csv) <(head -1 $O/$p/timeline.csv) || t="$t (row 0 differs)"
  [ "$a" = "$b" ] || rc=1
  echo "$p result $([ "$a" = "$b" ] && echo same || echo DIFFERS) timeline $t | G109: $a | new: $b"
done
exit $rc
