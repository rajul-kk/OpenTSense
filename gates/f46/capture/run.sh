#!/bin/bash
# F46: TT activity capture of the 5 new Embench programs, on the exact simulator and layout of G109's run
# (gates/g81b/runs/g109-ibex-tt: G81B_SRC=gates/g100/runs/ibex-1400, G81B_LAYOUT=../../_build/g99/asap7-ibex-1400).
#  1. build at LSF 1; dry sims (no windows) -> dry.log in G81b's format; 2. scale factors by G81b's rule (scale.py);
#  3. rebuild at those factors; 4. windows by gates/g81b/windows.py (idle from G109's own pass-1 log, not re-run);
#  5. windowed sims, 2 at a time; 6. OpenSTA power per window, one at a time.
# Nothing here scores anything: the new tag stays sealed until F46's registration is queued.
# Usage: gates/f46/capture/run.sh <run_id>
set -uo pipefail
cd "$(dirname "$0")/../../.."
ID=$1; R=gates/f46/capture/runs/$ID; G=gates/g81b/runs/g109-ibex-tt; L=../../_build/g99/asap7-ibex-1400
[ -e $R ] && { echo "$R exists: use a new run id"; exit 1; }
mkdir -p $R
set -a; . docker/versions.env; set +a
REPO=$(pwd -W 2>/dev/null || pwd); B=$(cd $L && (pwd -W 2>/dev/null || pwd)) || { echo "layout $L missing"; exit 1; }
dk() { MSYS_NO_PATHCONV=1 docker run --rm -v "$REPO:/work" -w /work "$@"; }
S=/work/$G/sim/obj/simv; MAX=20000000   # cap only; G81b used 6e6 (its longest loop, xgboost, ran 4.98e6 cycles)
sha256sum $G/sim/obj/simv $G/sim/netlist.v $G/idle_pass1/run.log $L/results/asap7/ibex/base/6_final.{odb,sdc,spef} > $R/inputs.sha256 || { echo "input hashing failed"; exit 1; }
t0=$(date +%s)
dk opentsense:g81b-cc bash gates/f46/capture/build_sw.sh $R/sw1 - > $R/sw1_build.log 2>&1 || { echo "LSF-1 build failed"; tail $R/sw1_build.log; exit 1; }
mkdir -p $R/dry
echo cubic minver nbody primecount st | tr ' ' '\n' | xargs -P 2 -I{} bash -c \
  "s=\$(date +%s); MSYS_NO_PATHCONV=1 docker run --rm -v '$REPO:/work' -w /work/$R/dry opentsense:g93a bash -c 'mkdir -p {} && cd {} && $S +hex=/work/$R/sw1/{}.hex +max=$MAX > run.log 2>&1'; echo \"{} wall_s=\$(( \$(date +%s)-s )) \$(grep RESULT $R/dry/{}/run.log)\"" | tee $R/dry.log
t1=$(date +%s)
dk opentsense:g93a python gates/f46/capture/scale.py $R/dry.log $R/scale.txt > $R/scale.log 2>&1 || { echo "scale factors refused"; cat $R/scale.log; exit 1; }
dk opentsense:g81b-cc bash gates/f46/capture/build_sw.sh $R/sw $R/scale.txt > $R/sw_build.log 2>&1 || { echo "build failed"; tail $R/sw_build.log; exit 1; }
cp $R/sw_build.log $R/sw/build.log
dk opentsense:g93a python gates/g81b/windows.py $R/dry.log $R/scale.txt $G/idle_pass1/run.log $R/windows > $R/windows.log 2>&1 || { echo "windows failed"; cat $R/windows.log; exit 1; }
rm -f $R/windows/idle.txt
t2=$(date +%s)
ls $R/windows/*.txt | xargs -n1 basename | sed 's/\.txt$//' | xargs -P 2 -I{} bash -c \
  "s=\$(date +%s); MSYS_NO_PATHCONV=1 docker run --rm -v '$REPO:/work' -w /work/$R opentsense:g93a bash -c 'mkdir -p {} && cd {} && \
   $S +hex=/work/$R/sw/{}.hex +max=$MAX +windows=/work/$R/windows/{}.txt +win_len=1000 +vcd_prefix=raw_ > run.log 2>&1; rc=\$?; \
   for f in raw_*.vcd; do [ -e \"\$f\" ] || continue; python /work/gates/g81a/vcd_names.py /work/$G/sim/netlist.v \$f w\${f#raw_} > /dev/null && rm \$f || rc=4; done; exit \$rc'; \
   echo \"{} exit=\$? wall_s=\$(( \$(date +%s)-s )) \$(grep -h RESULT $R/{}/run.log) \$(grep -h WINDOWS $R/{}/run.log)\"" | tee $R/sims.log
t3=$(date +%s)
for d in $(ls $R/windows/*.txt | xargs -n1 basename | sed 's/\.txt$//'); do
  mkdir -p $R/$d/power
  for v in $R/$d/w*.vcd; do
    [ -e "$v" ] || continue
    n=$(basename $v .vcd)
    dk -v "$B:/build/asap7-ibex:ro" -e RES=/build/asap7-ibex/results/asap7/ibex/base -e CORNER=TT -e VTS=RVT -e VCD=/work/$v -e VCD_SCOPE=tb/dut \
      "$ORFS_IMAGE" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /work/opentsense/power/vcd_power.tcl > $R/$d/power/$n.txt 2>&1
  done
  echo "$d power: $(ls $R/$d/power | wc -l) windows; $(grep -h -m1 Annotated $R/$d/power/*.txt | sort | uniq -c | tr '\n' ' ')"
done | tee $R/power.log
t4=$(date +%s)
dk -e PYTHONPATH=/work opentsense:g93a python gates/f46/capture/check.py $R 2>&1 | tee $R/check.log
RC=${PIPESTATUS[0]}
echo "{\"build_dry_s\": $((t1-t0)), \"scale_windows_s\": $((t2-t1)), \"sims_s\": $((t3-t2)), \"power_s\": $((t4-t3)), \"total_s\": $(( $(date +%s)-t0 ))}" | tee $R/timing.json
echo "EXIT=$RC"
exit $RC
