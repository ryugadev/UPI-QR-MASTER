"""Dump Settings Store hiện tại để verify proxy/reg config."""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
DB = ROOT / "runtime" / "data.db"

if not DB.exists():
    print(f"[FAIL] DB không tồn tại: {DB}", flush=True)
    sys.exit(1)

c = sqlite3.connect(str(DB))
cur = c.cursor()
cur.execute("SELECT key, value FROM settings ORDER BY key")
rows = cur.fetchall()
print(f"Total settings: {len(rows)}", flush=True)
print("=" * 78, flush=True)
for k, v in rows:
    val_short = v if len(v) < 100 else v[:97] + "..."
    print(f"{k}: {val_short}", flush=True)
c.close()
