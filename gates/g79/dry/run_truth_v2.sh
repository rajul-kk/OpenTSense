#!/bin/bash
# G79 dry step 2 truth v2 (310 ms warm preamble): the 16 train/cal traces at 0.125 ms in the pinned G94 image (resumable per program; rerun
# the same command to resume). Fresh private cgroup v2 for memory.peak. Run under with_slot.sh (heavy, Docker).
cd /d/Work/FYP-search/fyp/opentsense || exit 2
mkdir -p gates/g79/runs
python C:/Users/rajul/.looptools/eventlog.py emit g79-truth-v2 start out=gates/g79/runs/truth-v2
MSYS_NO_PATHCONV=1 docker run --rm --memory 6g --cgroupns private -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/truth.py gates/g79/runs/truth-v2 --preamble-ms 310
rc=$?
python C:/Users/rajul/.looptools/eventlog.py emit g79-truth-v2 end rc=$rc
exit $rc
