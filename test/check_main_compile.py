"""Bytecode compile `ideal_qr_tool/backend/app/main.py` để bắt lỗi ngoài AST.

Vẫn KHÔNG import module (tránh chạy factory ở module level). Chỉ dùng
`py_compile.compile()` với write_bytecode=False.
"""

from __future__ import annotations

import py_compile
import sys
from pathlib import Path

TARGET = (
    Path(__file__).resolve().parent.parent
    / "ideal_qr_tool"
    / "backend"
    / "app"
    / "main.py"
)


def main() -> int:
    if not TARGET.exists():
        print(f"[FAIL] target not found: {TARGET}", flush=True)
        return 1
    try:
        py_compile.compile(str(TARGET), doraise=True)
    except py_compile.PyCompileError as exc:
        print(f"[FAIL] py_compile error: {exc}", flush=True)
        return 1
    print(f"[PASS] {TARGET} — py_compile OK", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
