"""Parse AST của `ideal_qr_tool/backend/app/main.py` để verify syntax.

Không import module (tránh side-effect module-level `app = create_app()`
sẽ chạm filesystem/DB). Chỉ `ast.parse` để bắt lỗi cú pháp/indent.
"""

from __future__ import annotations

import ast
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
    source = TARGET.read_text(encoding="utf-8")
    try:
        ast.parse(source, filename=str(TARGET))
    except SyntaxError as exc:
        print(f"[FAIL] SyntaxError in {TARGET}: {exc}", flush=True)
        return 1
    print(f"[PASS] {TARGET} — AST parse OK ({len(source)} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
