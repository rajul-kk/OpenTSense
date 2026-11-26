#!/bin/bash
# G79 dry 1c launch (owner "run it", 21 Nov, below the 8 GB free-RAM rule: per-occasion yes). Pinned G94 image,
# 6 GiB container cap, fresh private cgroup v2 for memory.peak. Log beside the run; rc appended.
cd /d/Work/FYP-search/fyp/opentsense || exit 2
LOG=gates/g79/runs/cost-v1.log
mkdir -p gates/g79/runs
python C:/Users/rajul/.looptools/eventlog.py emit g79-cost start out=gates/g79/runs/cost-v1
MSYS_NO_PATHCONV=1 docker run --rm --memory 6g --cgroupns private -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/cost.py gates/g79/runs/cost-v1 > "$LOG" 2>&1
rc=$?
echo "rc=$rc" >> "$LOG"
python C:/Users/rajul/.looptools/eventlog.py emit g79-cost end rc=$rc
