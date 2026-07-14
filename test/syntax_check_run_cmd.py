"""Syntax check cho `app/cli/commands/run.py` (Task 41.1).

Parse AST + compile bytecode. KHÔNG import module (tránh kéo theo side
effect init của app.bootstrap). Chỉ verify file parse hợp lệ Python.
"""

from __future__ import annotations

import py_compile
import sys
from pathlib import Path

_TARGET = (
    Path(__file__).resolve().parent.parent
    / "ideal_qr_tool"
    / "backend"
    / "app"
    / "cli"
    / "commands"
    / "run.py"
)


def main() -> int:
    if not _TARGET.is_file():
        print(f"[FAIL] Không thấy file: {_TARGET}", flush=True)
        return 1

    print(f"[..] Compile {_TARGET}", flush=True)
    try:
        py_compile.compile(str(_TARGET), doraise=True)
    except py_compile.PyCompileError as ex:
        print(f"[FAIL] py_compile error: {ex}", flush=True)
        return 1

    print(f"[PASS] run.py compile OK ({_TARGET.stat().st_size} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
