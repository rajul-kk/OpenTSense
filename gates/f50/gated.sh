#!/bin/bash
# F50 gated run, registration section 5: step 1 (test-program gating rows), then step 2 (case sets, scoring, verdict).
set -euo pipefail
cd "$(dirname "$0")/../.."
TEST=$(python -c "import json; print(' '.join(json.load(open('gates/g84/dry/cases.json'))['programs_by_split']['test']))")
python gates/f50/dry/gating.py --gated gates/f50/runs/gated/gating-test.jsonl $TEST
python gates/f50/run.py gates/f50/dry/gating-v2.jsonl gates/f50/runs/gated/gating-test.jsonl gates/f50/runs/gated
