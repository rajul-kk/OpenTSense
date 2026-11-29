#!/bin/bash
# G79 gated test truth (310 ms warm preamble): the 4 G84 test traces at 0.125 ms in the pinned G94 image
# (resumable per program; rerun the same command to resume). Fresh private cgroup v2 for memory.peak.
# Launch from Git Bash under the owner's heavy slot (deck/truth-v2 peaks 1.53-1.95 GB -> 3 GB claim; 4 units ~30-35 min -> 60 min):
#   C:/Users/rajul/.looptools/with_slot.sh D:/Work/FYP-search/fyp/opentsense g79-truth-test heavy 3 60 0 \
#     gates/g79/runs/truth-test.log bash gates/g79/dry/run_truth_test.sh
cd /d/Work/FYP-search/fyp/opentsense || exit 2
mkdir -p gates/g79/runs
python C:/Users/rajul/.looptools/eventlog.py emit g79-truth-test start out=gates/g79/runs/truth-test
MSYS_NO_PATHCONV=1 docker run --rm --memory 6g --cgroupns private -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/truth.py gates/g79/runs/truth-test --split test --preamble-ms 310
rc=$?
python C:/Users/rajul/.looptools/eventlog.py emit g79-truth-test end rc=$rc
exit $rc
