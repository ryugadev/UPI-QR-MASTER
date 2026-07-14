"""Syntax check cho app/cli/commands/settings_cmd.py (Task 41.3).

Parse AST + compile bytecode để verify syntax OK, không import runtime (tránh
kéo async loop / DB / settings vào chỉ để check syntax).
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
    / "commands"
    / "settings_cmd.py"
)


def main() -> int:
    if not TARGET.exists():
        print(f"[FAIL] File không tồn tại: {TARGET}", flush=True)
        return 1

    # AST parse — bắt SyntaxError sớm với thông báo rõ ràng.
    try:
        source = TARGET.read_text(encoding="utf-8")
        ast.parse(source, filename=str(TARGET))
        print(f"[PASS] ast.parse OK :: {TARGET.name}", flush=True)
    except SyntaxError as ex:
        print(
            f"[FAIL] ast.parse SyntaxError :: {TARGET.name} :: "
            f"line={ex.lineno} offset={ex.offset} msg={ex.msg}",
            flush=True,
        )
        return 1

    # py_compile — verify bytecode compile được (tương đương `python -m py_compile`).
    try:
        py_compile.compile(str(TARGET), doraise=True)
        print(f"[PASS] py_compile OK :: {TARGET.name}", flush=True)
    except py_compile.PyCompileError as ex:
        print(f"[FAIL] py_compile :: {TARGET.name} :: {ex}", flush=True)
        return 1

    print("[PASS] settings_cmd.py syntax OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
