#!/usr/bin/env bash
# Isolate: chạy từng test case riêng để xác định test nào leak thread.

set -u
BACKEND_DIR="/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/ideal_qr_tool/backend"
TIMEOUT_SEC=8

run_one() {
  local target="$1"
  local log="/tmp/task36_iso_$(echo "$target" | tr '/:' '_').log"
  rm -f "$log"
  cd "$BACKEND_DIR" || exit 2
  .venv/bin/python -m pytest "$target" -v > "$log" 2>&1 &
  local pid=$!
  local elapsed=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$elapsed" -ge "$TIMEOUT_SEC" ]; then
      echo "[HANG ${TIMEOUT_SEC}s] $target"
      kill -9 "$pid" 2>/dev/null
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done
  echo "[OK ${elapsed}s] $target"
}

run_one "tests/unit/test_smoke_startup.py::test_startup_ok_loopback_empty_token"
run_one "tests/unit/test_smoke_startup.py::test_startup_ok_non_loopback_with_seeded_token"
run_one "tests/unit/test_smoke_startup.py::test_startup_fail_non_loopback_empty_token"
