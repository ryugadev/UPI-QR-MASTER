#!/usr/bin/env bash
# So sánh: chạy test_startup_smoke.py (đã có, TestClient sync) và
# test_smoke_startup.py (mới, async lifespan) để xem cả 2 có cùng hang
# shutdown không → xác định root cause là kiến trúc chung hay chỉ test mới.

set -u

BACKEND_DIR="/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/ideal_qr_tool/backend"
TIMEOUT_SEC=15

run_one() {
  local target="$1"
  local log="/tmp/task36_$(basename "$target" .py).log"
  rm -f "$log"
  cd "$BACKEND_DIR" || exit 2
  .venv/bin/python -m pytest "$target" -v > "$log" 2>&1 &
  local pid=$!
  local elapsed=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$elapsed" -ge "$TIMEOUT_SEC" ]; then
      echo "=== [$target] TIMEOUT after ${TIMEOUT_SEC}s ==="
      kill -9 "$pid" 2>/dev/null
      grep -E "passed|failed|error" "$log" | tail -5
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done
  wait "$pid"
  local exit_code=$?
  echo "=== [$target] exited cleanly (exit=$exit_code, elapsed=${elapsed}s) ==="
  grep -E "passed|failed|error" "$log" | tail -5
}

run_one "tests/unit/test_startup_smoke.py"
echo
run_one "tests/unit/test_smoke_startup.py"
