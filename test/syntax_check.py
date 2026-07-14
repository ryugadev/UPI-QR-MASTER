#!/usr/bin/env python3
"""Parse AST cho toàn bộ Python source sau khi merge."""

from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {".git", ".gitnexus", ".venv", "gpt_tool", "merge_base"}


def main() -> None:
    checked = 0
    failures: list[str] = []
    for path in sorted(ROOT.rglob("*.py")):
        if any(part in EXCLUDED_PARTS for part in path.parts):
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            checked += 1
        except (OSError, SyntaxError, UnicodeError) as exc:
            failures.append(f"{path.relative_to(ROOT)}: {exc}")
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"syntax OK: {checked} Python files")


if __name__ == "__main__":
    main()
