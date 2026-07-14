"""Syntax check cho `app/cli/bootstrap.py` (task 39.3).

Chạy: `python3 test/syntax_check_cli_bootstrap.py`

Chỉ parse AST — KHÔNG import (tránh side-effect từ app.bootstrap khi chưa
cài dependencies). Đủ để confirm không có typo/indent/import syntax error.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "ideal_qr_tool" / "backend" / "app" / "cli" / "bootstrap.py"


def main() -> int:
    if not TARGET.is_file():
        print(f"[FAIL] file không tồn tại: {TARGET}", flush=True)
        return 1

    source = TARGET.read_text(encoding="utf-8")
    try:
        ast.parse(source, filename=str(TARGET))
    except SyntaxError as exc:
        print(f"[FAIL] SyntaxError {TARGET}:{exc.lineno}:{exc.offset} — {exc.msg}", flush=True)
        return 1

    print(f"[PASS] syntax OK :: {TARGET}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
