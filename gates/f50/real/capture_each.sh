#!/bin/bash
# F50 part (b): capture.sh one program per call, so each program's VCDs are powered and deleted before the next
# program is simulated (D: space). Stops at the first failure. Runs a frozen copy of capture.sh (next to it, so its
# paths still resolve): bash reads scripts as it goes, so editing capture.sh under a running job would corrupt it.
# --sealed is passed through to every call (F50b's registered test capture only).
# Usage (from opentsense/): bash gates/f50/real/capture_each.sh [--sealed] <run_id> <program>...
cd "$(dirname "$0")/../../.."
S=""; [ "${1:-}" = --sealed ] && { S=--sealed; shift; }
ID=$1; shift
C=gates/f50/real/.capture-$ID.sh
cp gates/f50/real/capture.sh $C || exit 2
for p in "$@"; do
  bash $C $S "$ID" "$p" || { echo "capture_each: $p failed"; rm -f $C; exit 1; }
done
rm -f $C
