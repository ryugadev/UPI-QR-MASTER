"""Syntax + import check cho api/routes_settings.py (task 24.1).

Chỉ parse AST + compile bytecode để phát hiện SyntaxError sớm — KHÔNG chạy
integration test (user yêu cầu "code hết đi đã rồi test sau").
"""

from __future__ import annotations

import ast
import py_compile
import sys
from pathlib import Path

TARGET = (
    Path(__file__).resolve().parent.parent
    / "ideal_qr_tool"
    / "backend"
    / "app"
    / "api"
    / "routes_settings.py"
)


def main() -> int:
    if not TARGET.is_file():
        print(f"[FAIL] target không tồn tại: {TARGET}", flush=True)
        return 1

    source = TARGET.read_text(encoding="utf-8")

    try:
        ast.parse(source, filename=str(TARGET))
    except SyntaxError as err:
        print(f"[FAIL] ast.parse: {err}", flush=True)
        return 1
    print(f"[PASS] ast.parse — {TARGET.name}", flush=True)

    try:
        py_compile.compile(str(TARGET), doraise=True)
    except py_compile.PyCompileError as err:
        print(f"[FAIL] py_compile: {err}", flush=True)
        return 1
    print(f"[PASS] py_compile — {TARGET.name}", flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
