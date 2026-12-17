#!/bin/bash
# Clean-install dry run: export a commit, run the README quick start install and pytest in a new venv, then G102
# in place of its scoring line (no case set ships).
# Usage: bash gates/f47/dry/clean_install.sh <commit> <empty dir> [--upgrade-pip]   (from the repo root; one timed
#        line per step; exits non-zero if any step fails; --upgrade-pip upgrades the venv's pip first, a deviation)
set -u
commit=$1
mkdir -p "$2" && dir=$(cd "$2" && pwd) && [ -z "$(ls -A "$dir")" ] || { echo "need an empty dir: $2"; exit 2; }
fail=0
step() { local name=$1; shift; local t0=$SECONDS; "$@" > "$dir/$name.log" 2>&1; local rc=$?
         echo "$name rc=$rc s=$((SECONDS - t0))"; [ $rc -eq 0 ] || fail=1; return $rc; }
mkdir -p "$dir/src"
step export bash -o pipefail -c "git archive '$commit' | tar -x -C '$dir/src'" || exit 1
cd "$dir/src" || exit 1
step venv python -m venv "$dir/venv" || exit 1
bin=$dir/venv/Scripts; [ -d "$bin" ] || bin=$dir/venv/bin
export PATH="$bin:$PATH"
[ "${3:-}" = --upgrade-pip ] && { step pip python -m pip install --upgrade pip || exit 1; }
step install pip install -e ".[dev]" || exit 1
step pytest pytest
step g102 python gates/g102/run.py "$dir/g102_out"
exit $fail
