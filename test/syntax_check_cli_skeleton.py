"""Task 39.1 — verify syntax skeleton package `app.cli` (Requirement 15.1, 15.9).

Compile-check bằng `py_compile` cho từng file skeleton mới tạo. In
`[PASS]/[FAIL] <path>` theo từng file để dễ định vị lỗi (không gom output).
"""

from __future__ import annotations

import py_compile
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_ROOT = REPO_ROOT / "ideal_qr_tool" / "backend" / "app" / "cli"

TARGETS = [
    CLI_ROOT / "__init__.py",
    CLI_ROOT / "__main__.py",
    CLI_ROOT / "main.py",
    CLI_ROOT / "bootstrap.py",
    CLI_ROOT / "formatters.py",
    CLI_ROOT / "sse_consumer.py",
    CLI_ROOT / "commands" / "__init__.py",
]


def main() -> int:
    failures = 0
    total = len(TARGETS)
    for idx, path in enumerate(TARGETS, start=1):
        label = f"[{idx}/{total}] {path.relative_to(REPO_ROOT)}"
        if not path.is_file():
            print(f"[FAIL] {label} :: file không tồn tại", flush=True)
            failures += 1
            continue
        try:
            py_compile.compile(str(path), doraise=True)
        except py_compile.PyCompileError as exc:
            print(f"[FAIL] {label} :: {exc.msg.strip()}", flush=True)
            failures += 1
        else:
            print(f"[PASS] {label} :: syntax OK", flush=True)
    print(f"--- {total - failures}/{total} passed ---", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
