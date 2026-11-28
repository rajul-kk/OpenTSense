#!/bin/bash
# G79 Amendment 2 stimulus truth solve stage in the pinned G94 image.
# Recipe: heavy slot (with_slot.sh, Docker), ~1.6 GB peak container RAM (6g cap),
# ~68 min for 6 units (6 x 1,660 slots at 0.41 s/slot prior from cost-v1.json).
# Fresh private cgroup v2 for memory.peak; --network none.
# Usage:
#   bash gates/g79/dry/run_stim.sh [repo_relative_out_dir] [--resume] [--units s100,...]
# Refuses to overwrite an existing record directory unless --resume is passed (and refuses
# to overwrite a completed record.json even with --resume).
set -uo pipefail

REPO="/d/Work/FYP-search/fyp/opentsense"
cd "$REPO" || exit 2

OUT="gates/g79/runs/stim-v1"
RESUME=0
PASS_ARGS=()

if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
  RAW_OUT="${1//\\//}"
  shift
  case "$RAW_OUT" in
    "$REPO"/*) OUT="${RAW_OUT#"$REPO"/}" ;;
    [Dd]:/Work/FYP-search/fyp/opentsense/*) OUT="${RAW_OUT#*:/*opentsense/}" ;;
    /*|[A-Za-z]:/*)
      echo "run_stim.sh: OUT must be inside $REPO, got $RAW_OUT" >&2
      exit 2
      ;;
    *) OUT="$RAW_OUT" ;;
  esac
fi

while [ $# -gt 0 ]; do
  case "$1" in
    --resume)
      RESUME=1
      shift
      ;;
    *)
      PASS_ARGS+=("$1")
      shift
      ;;
  esac
done

if [ -e "$OUT" ]; then
  if [ "$RESUME" -ne 1 ]; then
    echo "run_stim.sh: $OUT already exists; choose a new versioned dir or pass --resume" >&2
    exit 2
  fi
  if [ ! -f "$OUT/record.json" ]; then
    echo "run_stim.sh: --resume requested but $OUT/record.json does not exist" >&2
    exit 2
  fi
  if python -c 'import json, sys; sys.exit(0 if json.load(open(sys.argv[1]))["complete"] is True else 1)' "$OUT/record.json" 2>/dev/null; then
    echo "run_stim.sh: $OUT/record.json is already complete; refusing to overwrite" >&2
    exit 2
  fi
elif [ "$RESUME" -eq 1 ]; then
  echo "run_stim.sh: --resume requested but $OUT does not exist" >&2
  exit 2
fi

# Verify pinned input bundle and record stage/code hashes before launching Docker.
OPENBLAS_NUM_THREADS=2 python - <<'PY' || exit 2
import hashlib
from pathlib import Path

PINS = {
    "gates/g79/dry/record/excite-probe-v3.json": "060e518c3dcba3a4dccfee4a2f731d7e45cef1fb55bd14f905819661a2e2d1f3",
    "gates/g79/runs/step-deck-v1/plan.json": "40825c1279fc6345d947dc102da5db0658cdada5cdcd3730c78dbdf0e3da30ad",
    "gates/g79/runs/step-deck-v1/loads.npz": "fad98d925ea2524e8a35c9e87c79390f1895fbdaf6b43023b5e8e8aeac742190",
    "configs/stacks/g71_3d.yaml": "2ec9d132844bcb400620afe20913fd5aaa66d2d48f767fcfbe9d8ba79330ee45",
}
STAGE_FILES = (
    "gates/g79/dry/run_stim.sh",
    "gates/g79/dry/stim_solve.py",
    "gates/g79/dry/excite_probe.py",
    "gates/g79/dry/deck_solve.py",
    "gates/g79/dry/truth.py",
    "gates/g79/dry/cost.py",
    "gates/g79/dry/floor.py",
)

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

for rel, expected in PINS.items():
    p = Path(rel)
    if not p.is_file():
        raise SystemExit(f"missing pinned bundle input: {rel}")
    got = sha256_file(p)
    if got != expected:
        raise SystemExit(f"pinned bundle hash mismatch for {rel}: got {got}, expected {expected}")
    print(f"bundle_pin_ok {rel} {got}")

for rel in STAGE_FILES:
    p = Path(rel)
    if not p.is_file():
        raise SystemExit(f"missing stage file: {rel}")
    print(f"stage_sha256 {rel} {sha256_file(p)}")
PY

mkdir -p "$(dirname "$OUT")"
python C:/Users/rajul/.looptools/eventlog.py emit g79-stim start out="$OUT" resume="$RESUME" args="${PASS_ARGS[*]}"
MSYS_NO_PATHCONV=1 docker run --rm --network none --memory 6g --cgroupns private \
  -v "$(pwd -W):/work" -w /work -e PYTHONPATH=/work -e OPENBLAS_NUM_THREADS=2 \
  sha256:bc6e5483861a03dca64c1d1d85888e91faa30f1d04acb9906a87be772a8642c8 \
  python -B gates/g79/dry/stim_solve.py solve "/work/$OUT" "${PASS_ARGS[@]}"
rc=$?
python C:/Users/rajul/.looptools/eventlog.py emit g79-stim end rc=$rc
exit $rc
