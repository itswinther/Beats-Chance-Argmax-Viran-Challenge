#!/usr/bin/env bash
# One command that says whether the whole project works.
# Add this project's real checks as `step` lines below. Keep it fast.
set -u
cd "$(dirname "$0")"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
fail=0
steps=0
step() {
  local name="$1"; shift
  steps=$((steps + 1))
  if "$@" >"$log" 2>&1; then
    echo "ok    $name"
  else
    echo "FAIL  $name"
    tail -n 15 "$log" | sed 's/^/      /'
    fail=1
  fi
}

# step "tests"            <test command>
# step "build"            <build command>
# step "main flow"        <scripted end-to-end run>
# step "baseline is zero" <do-nothing run scores 0>

# Python from the project venv (uv). Install: uv venv .venv && uv pip install --python .venv duckdb tzdata
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else echo "FAIL  no .venv: run 'uv venv .venv && uv pip install --python .venv duckdb tzdata'"; echo FAIL; exit 1; fi
export PYTHONIOENCODING=utf-8

step "no personal e-mails"    "$PY" -I scripts/check_no_personal.py
step "contract imports"       "$PY" -I -c "import sys; sys.path.insert(0,'pipeline'); import contract, check_cases"
step "lanes merge"            "$PY" -I pipeline/merge_lanes.py
step "cases and rules valid"  "$PY" -I pipeline/check_cases.py --min-cases 1
step "rule lifts recompute"   "$PY" -I scripts/backtest/check_all.py
step "rule search recomputes" "$PY" -I scripts/search/search.py --check
step "flags and checks build"  bash -c '"$0" -I pipeline/flags.py && "$0" -I pipeline/checks.py' "$PY"
step "page builds"            "$PY" -I site/build.py
step "hero moment (Edge)"     node tests/hero.spec.mjs
step "watcher smoke (offline)" "$PY" -I tests/watcher_smoke.py

if [ "$steps" -eq 0 ]; then
  echo "FAIL  no checks configured yet: add at least one step line to verify.sh"
  fail=1
fi
if [ "$fail" -eq 0 ]; then echo PASS; else echo FAIL; fi
exit "$fail"
