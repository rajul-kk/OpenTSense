#!/bin/bash
# F50 part (b): G81b's activity capture on the clock-gated ibex layout (flow.sh), reusing G109's software, windows and
# idle pass-1 log (gates/g81b/runs/g109-ibex-tt) so every window covers the same cycles as G109's.
#  0. layout inputs (once): netlist, cell models (G100's, which hold ICGx1), placement csv;
#  1. Verilator build (G81b's build_sim.sh with G81B_SRC);  2. windowed sims, 2 at a time;  3. OpenSTA power per window.
# Each window's VCD is deleted once its power report is complete (check_power.py; a full set of VCDs is ~1.2 GB per program and
# filled D: on 28 Nov); run one or two programs per call so VCDs never pile up.
# Resumes per program: a program that passes simok (exit 0, RESULT = G109's, each window's VCD or power) is not re-simulated; a complete power file
# is not redone. Inputs are hashed into the run; a changed hash stops the run (A17), and any run but traincal must
# have traincal's inputs exactly.
# Programs: train/cal only unless the first argument is --sealed (F50b's registered run).
# Usage (host, from opentsense/): bash gates/f50/real/capture.sh [--sealed] <run_id> <program>...
set -uo pipefail
cd "$(dirname "$0")/../../.."
SEALED=0; [ "${1:-}" = --sealed ] && { SEALED=1; shift; }
ID=$1; shift; PROGS="$*"; [ -n "$PROGS" ] || { echo "no programs"; exit 2; }
R=gates/f50/real/runs/$ID; SRC=gates/f50/real/runs/layout; G=gates/g81b/runs/g109-ibex-tt
L=../../_build/f50/asap7-ibex-1400-icg; RES=$L/results/asap7/ibex/base
for p in $PROGS; do
  python - "$p" "$SEALED" <<'EOF' || exit 2
import json, sys
by = json.load(open("gates/g84/dry/cases.json", encoding="utf-8"))["programs_by_split"]
ok = set(by["train"]) | set(by["cal"]) | (set(by["test"]) if sys.argv[2] == "1" else set())
sys.exit(0 if sys.argv[1] in ok else f"refusing program {sys.argv[1]} (train/cal only without --sealed)")
EOF
done
set -a; . docker/versions.env; set +a
[ -f $RES/6_final.odb ] || { echo "no layout $RES"; exit 2; }
REPO=$(pwd -W 2>/dev/null || pwd); B=$(cd $L && (pwd -W 2>/dev/null || pwd))
dk() { MSYS_NO_PATHCONV=1 docker run --rm -v "$REPO:/work" -w /work "$@"; }
pw() {  # <vcd or none> <out txt> [loc csv]
  dk -v "$B:/build/asap7-ibex:ro" -e RES=/build/asap7-ibex/results/asap7/ibex/base -e CORNER=TT -e VTS=RVT -e VCD="$1" -e VCD_SCOPE=tb/dut ${3:+-e LOC=$3} \
    "$ORFS_IMAGE" /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit /work/opentsense/power/vcd_power.tcl > "$2" 2>&1
}
t0=$(date +%s)
if [ ! -f $SRC/power/ibex_loc.csv ]; then
  mkdir -p $SRC/sim/ibex $SRC/power
  sed 's/\r$//' $RES/6_final.v > $SRC/sim/ibex/netlist.v
  cp -r gates/g100/runs/ibex-1400/sim/models_ibex $SRC/sim/
  pw none $SRC/power/ibex_def.txt /work/$SRC/power/ibex_loc.csv
  [ -s $SRC/power/ibex_loc.csv ] || { echo "placement csv missing"; tail $SRC/power/ibex_def.txt; exit 1; }
  sha256sum $RES/6_final.odb > $SRC/odb.sha256
fi
sed 's/\r$//' $RES/6_final.v | cmp -s - $SRC/sim/ibex/netlist.v && sha256sum -c --quiet $SRC/odb.sha256 \
  || { echo "layout changed since $SRC was made; remove it"; exit 1; }
mkdir -p $R
{ sha256sum $RES/6_final.{odb,sdc,spef,v} $SRC/sim/ibex/netlist.v $SRC/power/ibex_loc.csv $SRC/sim/models_ibex/*.v \
    opentsense/power/vcd_power.tcl gates/g81b/build_sim.sh gates/g81b/regions.py gates/f50/real/tb/* gates/g81a/vl_models.py \
    gates/g81a/vcd_names.py gates/g84/dry/cases.json docker/versions.env $G/sw/*.hex $G/windows/*.txt $G/idle_pass1/run.log \
  && docker image inspect opentsense:g93a "$ORFS_IMAGE" --format '{{.Id}}'; } > $R/inputs.now.sha256 \
  || { echo "input hashing failed"; exit 1; }
if [ -f $R/inputs.sha256 ]; then cmp -s $R/inputs.sha256 $R/inputs.now.sha256 || { echo "inputs changed since this run started"; exit 1; }
else mv $R/inputs.now.sha256 $R/inputs.sha256; fi
rm -f $R/inputs.now.sha256
REF=gates/f50/real/runs/traincal/inputs.sha256   # every later run (the sealed test capture) uses traincal's inputs
[ "$ID" = traincal ] || cmp -s $REF $R/inputs.sha256 || { echo "inputs differ from traincal's ($REF)"; exit 1; }
[ -d $R/sw ] || cp -r $G/sw $R/sw; [ -d $R/windows ] || cp -r $G/windows $R/windows
[ -d $R/idle_pass1 ] || { mkdir -p $R/idle_pass1 && cp $G/idle_pass1/run.log $R/idle_pass1/; }
diff -rq $G/sw $R/sw > /dev/null && diff -rq $G/windows $R/windows > /dev/null && cmp -s $G/idle_pass1/run.log $R/idle_pass1/run.log \
  || { echo "run-local sw/windows/idle_pass1 copies differ from $G"; exit 1; }
S=/work/$R/sim/obj/simv; MAX=6000000
if [ ! -f $R/sim/built ]; then   # a marker, not -x: Git Bash reports -x false for simv (no .exe), so every call rebuilt
  rm -rf $R/sim
  dk -e G81B_SRC=$SRC -e G81B_TB=gates/f50/real/tb opentsense:g93a bash gates/g81b/build_sim.sh $R/sim > $R/sim_build.log 2>&1 || { echo "sim build failed"; tail $R/sim_build.log; exit 1; }
  touch $R/sim/built
fi
t1=$(date +%s)
wins() { seq -f "w%03g" 0 $(( $(grep -c . $R/windows/$1.txt) - 1 )); }
ANN=56289   # pins OpenSTA annotates on the gated netlist (every one of traincal's 339 windows; same layout by hash)
powered() {  # Total line, every placed instance listed, placed power > 0, ANN pins annotated (check_power.py)
  [ -f $R/$1/power/$2.txt ] && python gates/f50/real/check_power.py $SRC/power/ibex_loc.csv $R/$1/power/$2.txt $ANN
}
simok() {  # sim and VCD renaming exited 0, RESULT line (result, done, cycles) equals G109's, every window written,
           # and each window still has its VCD or already has its power (VCDs are deleted once powered: D: space)
  [ -f $R/$1/done ] && [ "$(grep -h RESULT $R/$1/run.log)" = "$(grep -h RESULT $G/$1/run.log)" ] \
    && grep -Eq "WINDOWS written=([0-9]+) requested=\1 truncated=0" $R/$1/run.log || return 1
  for w in $(wins $1); do [ -e $R/$1/$w.vcd ] || powered $1 $w || return 1; done
}
todo=""
for p in $PROGS; do
  if simok $p; then continue; fi
  rm -rf $R/$p; todo="$todo $p"
done
free_gb=$(( $(df -Pk . | awk 'NR==2 {print $4}') / 1048576 ))
[ -z "$todo" ] || [ $free_gb -ge 3 ] || { echo "only $free_gb GB free on this drive; sims need about 1.2 GB per program"; exit 1; }
echo $todo | tr ' ' '\n' | grep . | xargs -P 2 -I{} bash -c \
  "s=\$(date +%s); MSYS_NO_PATHCONV=1 docker run --rm -v '$REPO:/work' -w /work/$R opentsense:g93a bash -c 'mkdir -p {} && cd {} && \
   $S +hex=/work/$R/sw/{}.hex +max=$MAX +windows=/work/$R/windows/{}.txt +win_len=1000 +vcd_prefix=raw_ > run.log 2>&1; rc=\$?; \
   for f in raw_*.vcd; do [ -e \"\$f\" ] || continue; python /work/gates/g81a/vcd_names.py ../sim/netlist.v \$f w\${f#raw_} > /dev/null && rm \$f || rc=4; done; \
   [ \$rc -eq 0 ] && touch done; exit \$rc'; \
   echo \"{} exit=\$? wall_s=\$(( \$(date +%s)-s )) \$(grep -h RESULT $R/{}/run.log) \$(grep -h WINDOWS $R/{}/run.log)\"" | tee -a $R/sims.log
t2=$(date +%s)
bad=""; for p in $PROGS; do simok $p || bad="$bad $p"; done
[ -z "$bad" ] || { echo "sims failed or incomplete:$bad (see sims.log); no power run"; exit 1; }
for p in $PROGS; do
  mkdir -p $R/$p/power
  for w in $(wins $p); do
    powered $p $w || { pw /work/$R/$p/$w.vcd $R/$p/power/$w.txt.tmp && mv $R/$p/power/$w.txt.tmp $R/$p/power/$w.txt; }
    powered $p $w && rm -f $R/$p/$w.vcd   # the VCD is only needed for power; re-simulate to get it back
  done
  echo "$p power: $(ls $R/$p/power/*.txt | wc -l) windows; $(grep -h -m1 Annotated $R/$p/power/*.txt | sort | uniq -c | tr '\n' ' ')"
done | tee -a $R/power.log
miss=0; for p in $PROGS; do for w in $(wins $p); do powered $p $w || miss=$((miss+1)); done; done
[ $miss -eq 0 ] || { echo "$miss windows have no complete power report"; exit 1; }
echo "{\"build_s\": $((t1-t0)), \"sims_s\": $((t2-t1)), \"power_s\": $(( $(date +%s)-t2 )), \"programs\": \"$PROGS\"}" | tee -a $R/timing.jsonl
