#!/usr/bin/env python3
"""Đồng bộ web.auth_token cũ sang root Settings Store, không in secret."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE_DB = ROOT / "gpt_tool" / "runtime" / "data.db"
TARGET_DB = ROOT / "runtime" / "data.db"


def read_source_token() -> str:
    uri = f"file:{SOURCE_DB}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'web.auth_token'"
        ).fetchone()
    if not row:
        raise RuntimeError("gpt_tool Settings Store không có web.auth_token")
    value = json.loads(row[0])
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("web.auth_token nguồn không hợp lệ")
    return value.strip()


def main() -> None:
    from db import get_engine, get_settings_repo

    token = read_source_token()
    engine = get_engine(str(TARGET_DB))
    try:
        repo = get_settings_repo(engine)
        repo.set("web.auth_token", token)
        if repo.get("web.auth_token") != token:
            raise RuntimeError("verify token sau write-through thất bại")
    finally:
        engine.close()
    print("web.auth_token synced via SettingsRepository; restart server required")


if __name__ == "__main__":
    main()
