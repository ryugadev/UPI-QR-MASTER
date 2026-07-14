"""Syntax check nhanh cho app/cli/formatters.py (Task 40.1).

Chỉ parse AST + py_compile, không import runtime (để tránh phụ thuộc
sys.path của backend app package).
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
    / "cli"
    / "formatters.py"
)


def main() -> int:
    if not TARGET.exists():
        print(f"[FAIL] target not found: {TARGET}", flush=True)
        return 1

    source = TARGET.read_text(encoding="utf-8")

    try:
        ast.parse(source, filename=str(TARGET))
    except SyntaxError as exc:
        print(f"[FAIL] AST parse — {exc}", flush=True)
        return 1
    print(f"[PASS] AST parse — {TARGET.name}", flush=True)

    try:
        py_compile.compile(str(TARGET), doraise=True)
    except py_compile.PyCompileError as exc:
        print(f"[FAIL] py_compile — {exc}", flush=True)
        return 1
    print(f"[PASS] py_compile — {TARGET.name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
