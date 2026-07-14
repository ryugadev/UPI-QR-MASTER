"""Syntax check nhanh cho file property test task 8.5.

Chỉ parse AST — không import (tránh phụ thuộc app.core.* runtime), không
chạy pytest. Theo AGENTS.md: mọi verify phải nằm trong file `.py` thật ở
`test/`, cấm inline `python3 -c`.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / (
    "ideal_qr_tool/backend/tests/property/"
    "test_job_manager_concurrency_property.py"
)


def main() -> int:
    if not TARGET.exists():
        print(f"[FAIL] target not found: {TARGET}", flush=True)
        return 1
    source = TARGET.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(TARGET))
    except SyntaxError as ex:
        print(f"[FAIL] SyntaxError: {ex}", flush=True)
        return 1

    func_names: list[str] = [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    class_names: list[str] = [
        node.name for node in tree.body if isinstance(node, ast.ClassDef)
    ]

    print(f"[PASS] parsed OK :: {TARGET}", flush=True)
    print(f"[INFO] top-level classes: {class_names}", flush=True)
    print(f"[INFO] top-level functions: {func_names}", flush=True)

    required_test = (
        "test_running_count_never_exceeds_max_concurrent_and_no_job_left_behind"
    )
    if required_test not in func_names:
        print(f"[FAIL] missing required test function: {required_test}", flush=True)
        return 1
    print(f"[PASS] required test function present :: {required_test}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
