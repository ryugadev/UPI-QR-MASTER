#!/bin/bash
set -e
ENV=/etc/upi-qr-bot.env

echo "=== env before ==="
grep -E "APPROVE_RETRIES|JOB_TIMEOUT|MAX_CONCURRENT|MAX_PER_USER|QUEUE_CAPACITY" "$ENV" || true

# Áp config 30-phút / capacity ổn định:
# - APPROVE_RETRIES=500     : đủ 30p retry (500×3s = 1500s sleep + HTTP)
# - JOB_TIMEOUT_SECONDS=1800 : cắt cứng per-job 30p
# - MAX_CONCURRENT=100      : VPS 2CPU/1.9GB không kham 450 job song song
# - QUEUE_CAPACITY=300      : đệm khi worker đầy tạm thời
# - MAX_PER_USER=10         : mỗi user tối đa 10 job đồng thời
sed -i \
  -e 's|^APPROVE_RETRIES=.*|APPROVE_RETRIES=500|' \
  -e 's|^JOB_TIMEOUT_SECONDS=.*|JOB_TIMEOUT_SECONDS=1800|' \
  -e 's|^MAX_CONCURRENT=.*|MAX_CONCURRENT=100|' \
  -e 's|^MAX_PER_USER=.*|MAX_PER_USER=10|' \
  "$ENV"

# Thêm QUEUE_CAPACITY nếu chưa có, hoặc cập nhật
if grep -q '^QUEUE_CAPACITY=' "$ENV"; then
  sed -i 's|^QUEUE_CAPACITY=.*|QUEUE_CAPACITY=300|' "$ENV"
else
  echo "QUEUE_CAPACITY=300" >> "$ENV"
fi

echo "=== env after ==="
grep -E "APPROVE_RETRIES|JOB_TIMEOUT|MAX_CONCURRENT|MAX_PER_USER|QUEUE_CAPACITY" "$ENV"

# DB max_concurrent (win over env seed sau lần đầu). Đổi xuống 100 để đồng bộ.
DB=/var/lib/upi-qr-bot/state.db
echo "=== DB max_concurrent before ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key='limits.max_concurrent';"
sqlite3 "$DB" "UPDATE settings SET value='100' WHERE key='limits.max_concurrent';"
echo "=== DB max_concurrent after ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key='limits.max_concurrent';"
