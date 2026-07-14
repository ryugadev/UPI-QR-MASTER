"""Scan text tiếng Việt HIỂN THỊ CHO USER (bỏ qua code comment).

HTML: mọi text node + attribute title/placeholder/aria-label/alt có dấu VN.
JS: chỉ dòng KHÔNG bắt đầu bằng // (sau khi strip) và không nằm trong block
/* ... */ — heuristic đơn giản (loại phần lớn comment, chấp nhận vài false
positive ở comment cùng dòng với code — sẽ review tay).

Chạy: python3 test/scan_vietnamese_ui_visible.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
STATIC_DIR = ROOT / "web" / "static"

VN_CHAR_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
    r"ùúủũụưừứửữựỳýỷỹỵđ"
    r"ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"
    r"ÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]"
)


def scan_html(path: Path) -> list[tuple[int, str]]:
    hits = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines, start=1):
        if VN_CHAR_RE.search(line):
            hits.append((i, line.strip()))
    return hits


def scan_js(path: Path) -> list[tuple[int, str]]:
    hits = []
    lines = path.read_text(encoding="utf-8").splitlines()
    in_block_comment = False
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        if in_block_comment:
            if "*/" in stripped:
                in_block_comment = False
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped:
                in_block_comment = True
            continue
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        # Dòng có code + có thể có comment cuối dòng — vẫn báo để review tay
        # (không tách an toàn regex // trong string literal).
        if VN_CHAR_RE.search(line):
            hits.append((i, line.strip()))
    return hits


def main() -> int:
    total_hits = 0
    for f in sorted(STATIC_DIR.glob("*")):
        if f.suffix == ".html":
            hits = scan_html(f)
        elif f.suffix == ".js":
            hits = scan_js(f)
        else:
            continue
        if hits:
            print(f"\n=== {f.relative_to(ROOT)} ({len(hits)} dòng) ===", flush=True)
            for lineno, content in hits:
                print(f"  L{lineno}: {content[:180]}", flush=True)
            total_hits += len(hits)
    print(f"\n{'=' * 70}", flush=True)
    print(f"TỔNG (đã loại comment thuần): {total_hits} dòng", flush=True)
    print("=" * 70, flush=True)
    return 0 if total_hits == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
