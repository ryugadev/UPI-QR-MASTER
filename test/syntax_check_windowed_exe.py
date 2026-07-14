"""AST syntax check các file vừa sửa cho windowed exe mode.

Chạy: python3 test/syntax_check_windowed_exe.py
Exit 0 nếu OK, 1 nếu file nào có syntax error.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TARGETS = [
    "cli.py",
    "scripts/exe_entry.py",
    "scripts/gsh.spec",  # Python code embedded, cũng parse được
    "scripts/build_exe.py",
]


def check(path_str: str) -> bool:
    path = ROOT / path_str
    if not path.is_file():
        print(f"[FAIL] {path_str} — file không tồn tại", flush=True)
        return False
    try:
        source = path.read_text(encoding="utf-8")
        ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        print(f"[FAIL] {path_str} — SyntaxError line {exc.lineno}: {exc.msg}", flush=True)
        return False
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] {path_str} — {type(exc).__name__}: {exc}", flush=True)
        return False
    print(f"[PASS] {path_str}", flush=True)
    return True


def main() -> int:
    all_ok = True
    for i, tgt in enumerate(TARGETS, 1):
        print(f"[{i}/{len(TARGETS)}] check {tgt}", flush=True)
        if not check(tgt):
            all_ok = False
    print(f"\n=== Summary: {'ALL PASS' if all_ok else 'SOME FAILED'} ===", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
