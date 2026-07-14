#!/bin/bash
set -e
ENV=/etc/upi-qr-bot.env
DB=/var/lib/upi-qr-bot/state.db

echo "=== env before ==="
grep -E "APPROVE_RETRIES|JOB_TIMEOUT|MAX_PER_USER|MAX_CONCURRENT" "$ENV"

# Patch env: siết retry + timeout, mở MAX_PER_USER=10 (seed nếu DB chưa có)
sed -i \
  -e 's|^APPROVE_RETRIES=.*|APPROVE_RETRIES=50|' \
  -e 's|^JOB_TIMEOUT_SECONDS=.*|JOB_TIMEOUT_SECONDS=300|' \
  -e 's|^MAX_PER_USER=.*|MAX_PER_USER=10|' \
  "$ENV"

echo "=== env after ==="
grep -E "APPROVE_RETRIES|JOB_TIMEOUT|MAX_PER_USER|MAX_CONCURRENT" "$ENV"

echo "=== DB before ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key='limits.max_per_user_default';"
sqlite3 "$DB" "UPDATE settings SET value='10' WHERE key='limits.max_per_user_default';"
echo "=== DB after ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key='limits.max_per_user_default';"
