#!/bin/bash
# Runner cho Task 23.2 + 23.3 — chạy tuần tự, log realtime, không tail cuối.
set -u
BACKEND=/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/ideal_qr_tool/backend
cd "$BACKEND" || exit 2

echo "[RUN] task23.2 + task23.3 :: pytest starting"
"$BACKEND/.venv/bin/python" -u -m pytest \
  tests/unit/test_api_jobs_qr_status.py \
  tests/unit/test_api_jobs_qr_binary_content.py \
  -v --tb=short -p no:cacheprovider 2>&1
STATUS=$?
echo "[DONE] pytest exit=${STATUS}"
exit "$STATUS"
