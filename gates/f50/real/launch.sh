#!/bin/bash
# F50 part (b) host side: the clock-gated ibex flow in the pinned ORFS image (docker/versions.env), one heavy slot.
# usage (from opentsense/, Git Bash): bash gates/f50/real/launch.sh <synth|all> <clk_period_ps>
set -u
S=${1:-}; P=${2:-}; B=D:/Work/FYP-search/_build/f50
here=$(cd "$(dirname "$0")" && pwd)
set -a; . "$here/../../../docker/versions.env"; set +a
mkdir -p "$B"
cp "$here/flow.sh" "$B/flow.sh" && cp "$here/../../../opentsense/power/extract.tcl" "$B/extract.tcl" || exit 2
MSYS_NO_PATHCONV=1 docker run --rm --name "f50-icg-$S" --memory 4500m -v "$B:/work" "$ORFS_IMAGE" bash /work/flow.sh "$S" "$P"
rc=$?
echo "docker rc=$rc"; tail -1 "$B/summary.txt"
exit $rc
