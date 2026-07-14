"""Check running server proxy pool runtime via HTTP API without printing token.

Run:
    .venv/bin/python test/check_proxy_pool_runtime_api.py
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "runtime" / "data.db"
URL = "http://127.0.0.1:8083/api/proxy/pool"


def _load_token() -> str:
    conn = sqlite3.connect(DB)
    try:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'web.auth_token'"
        ).fetchone()
    finally:
        conn.close()
    if not row or not row[0]:
        raise RuntimeError("web.auth_token missing")
    value = json.loads(row[0])
    if not isinstance(value, str) or not value:
        raise RuntimeError("web.auth_token invalid")
    return value


def main() -> int:
    token = _load_token()
    proc = subprocess.run(
        [
            "curl",
            "-sS",
            "--max-time",
            "5",
            "-H",
            f"X-API-Token: {token}",
            URL,
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        print(f"curl failed rc={proc.returncode}: {proc.stderr[:200]}", flush=True)
        return 1
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print(f"non-json response: {proc.stdout[:200]}", flush=True)
        return 1
    runtime = data.get("runtime") if isinstance(data, dict) else None
    proxies = data.get("proxies") if isinstance(data, dict) else None
    print(
        "api proxy.pool "
        f"stored={len(proxies) if isinstance(proxies, list) else '?'} "
        f"runtime_total={runtime.get('total') if isinstance(runtime, dict) else '?'} "
        f"runtime_live={runtime.get('live') if isinstance(runtime, dict) else '?'} "
        f"runtime_dead={runtime.get('dead') if isinstance(runtime, dict) else '?'}",
        flush=True,
    )
    if not isinstance(runtime, dict):
        return 1
    if int(runtime.get("live") or 0) <= 0:
        print("[FAIL] running server runtime ProxyPool live=0", flush=True)
        return 1
    print("[PASS] running server runtime ProxyPool has live proxies", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
