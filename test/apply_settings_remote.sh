#!/bin/bash
set -e
DB=/var/lib/upi-qr-bot/state.db
echo "=== before ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key IN ('limits.max_per_user_default','limits.max_concurrent');"
sqlite3 "$DB" "UPDATE settings SET value = '3' WHERE key = 'limits.max_per_user_default';"
echo "=== after ==="
sqlite3 "$DB" "SELECT key, value FROM settings WHERE key IN ('limits.max_per_user_default','limits.max_concurrent');"
echo "=== restart ==="
systemctl restart upi-qr-bot.service
sleep 2
journalctl -u upi-qr-bot.service --no-pager -n 8 --since "10 seconds ago"
