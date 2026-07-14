"""AST syntax check for bootstrapper-related files.

Verify các file Python moi/sua trong task bootstrapper installer parse
duoc bang stdlib ast (khong can install deps thuc te).

Usage:
    python3 test/syntax_check_bootstrapper.py

Exit codes:
    0 = all files parse OK
    1 = at least one file failed
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Danh sach file .py can check (relative to root).
TARGETS = [
    "cli.py",
    "scripts/build_bootstrapper.py",
]


def check(path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"MISSING: {path}"
    try:
        source = path.read_text(encoding="utf-8")
    except Exception as exc:
        return False, f"READ ERR {path}: {type(exc).__name__}: {exc}"
    try:
        ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return False, f"SYNTAX  {path}: line {exc.lineno}: {exc.msg}"
    return True, f"OK      {path}"


def main() -> int:
    failed = 0
    for rel in TARGETS:
        ok, msg = check(ROOT / rel)
        print(msg)
        if not ok:
            failed += 1

    print(f"\n{len(TARGETS) - failed}/{len(TARGETS)} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
