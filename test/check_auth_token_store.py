#!/usr/bin/env python3
"""So sánh token Settings Store giữa root và cây gpt_tool mà không in secret."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_token(path: Path) -> str | None:
    if not path.exists():
        return None
    uri = f"file:{path}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'web.auth_token'"
        ).fetchone()
    if not row:
        return None
    value = json.loads(row[0])
    return value if isinstance(value, str) and value else None


def main() -> None:
    root_token = read_token(ROOT / "runtime" / "data.db")
    old_token = read_token(ROOT / "gpt_tool" / "runtime" / "data.db")
    print(
        "root_present=%s old_present=%s equal=%s root_len=%d old_len=%d"
        % (
            bool(root_token),
            bool(old_token),
            bool(root_token and old_token and root_token == old_token),
            len(root_token or ""),
            len(old_token or ""),
        )
    )


if __name__ == "__main__":
    main()
