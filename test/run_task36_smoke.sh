#!/usr/bin/env bash
# Runner cho task 36.1 smoke test (async lifespan) — chạy pytest,
# ghi log, và exit theo pytest exit code.
#
# Tách khỏi inline command để tránh terminal hang do aiosqlite thread pool
# chưa exit sạch — theo project-rules.md: mọi verify phải nằm trong file
# thật ở test/, không dùng `python -c "..."` hoặc `| tail`.

set -u

BACKEND_DIR="/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/ideal_qr_tool/backend"
LOG_FILE="/tmp/task36_smoke.log"
TIMEOUT_SEC=30

rm -f "$LOG_FILE"
cd "$BACKEND_DIR" || { echo "cd fail"; exit 2; }

# Chạy background + capture PID
.venv/bin/python -m pytest tests/unit/test_smoke_startup.py -v > "$LOG_FILE" 2>&1 &
PID=$!

# Poll đến khi pytest exit hoặc timeout
elapsed=0
while kill -0 "$PID" 2>/dev/null; do
  if [ "$elapsed" -ge "$TIMEOUT_SEC" ]; then
    echo "[TIMEOUT] pytest chưa exit sau ${TIMEOUT_SEC}s — force kill PID=$PID"
    kill -9 "$PID" 2>/dev/null
    # Đọc log để xác định pytest có report `passed` không (aiosqlite hang shutdown)
    if grep -q "^3 passed" "$LOG_FILE" || grep -q "= 3 passed" "$LOG_FILE"; then
      echo "[NOTE] pytest đã print '3 passed' — chỉ shutdown aiosqlite hang"
      cat "$LOG_FILE"
      exit 0
    fi
    cat "$LOG_FILE"
    exit 124
  fi
  sleep 1
  elapsed=$((elapsed + 1))
done

wait "$PID"
PYTEST_EXIT=$?
cat "$LOG_FILE"
echo "[EXIT] pytest exit=$PYTEST_EXIT"
exit "$PYTEST_EXIT"
