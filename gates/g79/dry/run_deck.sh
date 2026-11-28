#!/bin/bash
# G79 independent step-deck solve stage in the pinned G94 image (resumable per unit; rerun to resume).
# Usage: bash gates/g79/dry/run_deck.sh [repo_relative_out_dir] [--units ref,d4]
# Fresh private cgroup v2 for memory.peak. Run under with_slot.sh (heavy, Docker).
REPO="/d/Work/FYP-search/fyp/opentsense"
cd "$REPO" || exit 2

OUT="gates/g79/runs/step-deck-v1"
if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
  RAW_OUT="${1//\\//}"
  shift
  case "$RAW_OUT" in
    "$REPO"/*) OUT="${RAW_OUT#"$REPO"/}" ;;
    [Dd]:/Work/FYP-search/fyp/opentsense/*) OUT="${RAW_OUT#*:/*opentsense/}" ;;
    /*|[A-Za-z]:/*)
      echo "run_deck.sh: OUT must be inside $REPO, got $RAW_OUT" >&2
      exit 2
      ;;
    *) OUT="$RAW_OUT" ;;
  esac
fi

mkdir -p "$(dirname "$OUT")"
python C:/Users/rajul/.looptools/eventlog.py emit g79-step-deck start out="$OUT" args="$*"
MSYS_NO_PATHCONV=1 docker run --rm --memory 6g --cgroupns private -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/deck.py solve "/work/$OUT" "$@"
rc=$?
python C:/Users/rajul/.looptools/eventlog.py emit g79-step-deck end rc=$rc
exit $rc
