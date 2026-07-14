"""Fetch Camoufox binary + GeoIP database (with 24h local cache).

Được setup.bat (và có thể setup.sh) gọi để tránh escape hell khi embed
Python inline. Fail-fast: bất kỳ exception nào cũng bubble lên non-zero exit.

- Binary: idempotent (Camoufox tự skip nếu up-to-date).
- GeoIP (~66MB): cache tại ``runtime/geoip/GeoLite2-City.mmdb``, chỉ
  re-download nếu file > 24h hoặc chưa có.
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path


def main() -> int:
    # 1. Camoufox browser binary.
    from camoufox.pkgman import camoufox_path

    camoufox_path(download_if_missing=True)
    print("  Camoufox binary OK", flush=True)

    # 2. GeoIP database (optional extra).
    from camoufox.locale import ALLOW_GEOIP, MMDB_FILE

    if not ALLOW_GEOIP:
        print("  GeoIP extra chua install, skip", flush=True)
        return 0

    cache = Path("runtime/geoip/GeoLite2-City.mmdb")
    if cache.exists() and (time.time() - cache.stat().st_mtime) < 86400:
        MMDB_FILE.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache, MMDB_FILE)
        age_h = (time.time() - cache.stat().st_mtime) / 3600
        print(f"  GeoIP restored from cache (age: {age_h:.1f}h)", flush=True)
        return 0

    from camoufox.locale import download_mmdb

    download_mmdb()
    cache.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(MMDB_FILE, cache)
    print(f"  GeoIP cached to {cache}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
