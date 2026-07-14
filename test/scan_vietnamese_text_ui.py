"""Scan toàn bộ file UI (web/static/*.html, *.js, *.css) tìm text tiếng Việt còn sót.

Detect qua regex ký tự có dấu tiếng Việt (â, ă, đ, ê, ô, ơ, ư, dấu thanh...).
In ra file + line number + nội dung dòng để dịch tiếp.

Chạy: python3 test/scan_vietnamese_text_ui.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
STATIC_DIR = ROOT / "web" / "static"

# Ký tự đặc trưng tiếng Việt (có dấu) — không xuất hiện trong tiếng Anh thông thường.
VN_CHAR_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
    r"ùúủũụưừứửữựỳýỷỹỵđ"
    r"ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"
    r"ÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]"
)

_EXTS = (".html", ".js", ".css")


def scan_file(path: Path) -> list[tuple[int, str]]:
    hits = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return hits
    for i, line in enumerate(lines, start=1):
        if VN_CHAR_RE.search(line):
            hits.append((i, line.strip()))
    return hits


def main() -> int:
    total_hits = 0
    files_with_hits = 0
    for f in sorted(STATIC_DIR.glob("*")):
        if f.suffix not in _EXTS:
            continue
        hits = scan_file(f)
        if hits:
            files_with_hits += 1
            print(f"\n=== {f.relative_to(ROOT)} ({len(hits)} dòng) ===", flush=True)
            for lineno, content in hits:
                print(f"  L{lineno}: {content[:160]}", flush=True)
            total_hits += len(hits)
    print(f"\n{'=' * 70}", flush=True)
    print(f"TỔNG: {total_hits} dòng có tiếng Việt trong {files_with_hits} file", flush=True)
    print("=" * 70, flush=True)
    return 0 if total_hits == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
