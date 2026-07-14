"""CI verification: sau ``python -m camoufox fetch``, đảm bảo cache dir
thật sự tồn tại và có binary.

Exit 0 nếu OK, exit 2 nếu empty/missing. Print path để CI log capture.

Chạy từ workflow (thay cho inline python -c):
    python scripts/check_camoufox_cache.py
"""
from __future__ import annotations

import os
import sys

from platformdirs import user_cache_dir


def main() -> int:
    cache_path = user_cache_dir("camoufox")
    print(f"[check_camoufox_cache] path = {cache_path}", flush=True)
    if not os.path.isdir(cache_path):
        print("[check_camoufox_cache] FAIL: path không tồn tại", flush=True)
        return 2
    entries = os.listdir(cache_path)
    if not entries:
        print("[check_camoufox_cache] FAIL: path rỗng", flush=True)
        return 2
    print(f"[check_camoufox_cache] OK ({len(entries)} entries): {entries[:5]}",
          flush=True)
    # Tổng size để log
    total = 0
    for root, _dirs, files in os.walk(cache_path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    print(f"[check_camoufox_cache] total size: {total / 1_048_576:.1f} MB",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
