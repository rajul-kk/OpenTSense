#!/bin/bash
# G79 dry preamble pilot: depthconv with 310/400 ms train-mean preamble plus a steady deck (prehistory.md).
# the same command to resume). Fresh private cgroup v2 for memory.peak. Run under with_slot.sh (heavy, Docker).
cd /d/Work/FYP-search/fyp/opentsense || exit 2
mkdir -p gates/g79/runs
python C:/Users/rajul/.looptools/eventlog.py emit g79-preamble start out=gates/g79/runs/preamble-v1
MSYS_NO_PATHCONV=1 docker run --rm --memory 6g --cgroupns private -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/preamble_pilot.py gates/g79/runs/preamble-v1
rc=$?
python C:/Users/rajul/.looptools/eventlog.py emit g79-preamble end rc=$rc
exit $rc
