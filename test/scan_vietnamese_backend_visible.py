"""Scan text tieng Viet trong backend Python co kha nang render len UI.

Chi quet cac file trong web/ (route handlers + mail_modes registry) - noi
string literal co the serialize qua JSON response va hien thi truc tiep
tren frontend (input_help, label, error message, description...).

Bo qua dong comment thuan (bat dau bang # sau khi strip) va docstring dong
dau/cuoi chi chua triple-quote - chap nhan mot so false positive o comment
cung dong voi code, se review tay.

Chay: python3 test/scan_vietnamese_backend_visible.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
WEB_DIR = ROOT / "web"

VN_CHAR_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
    r"ùúủũụưừứửữựỳýỷỹỵđ"
    r"ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"
    r"ÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]"
)


def scan_py(path: Path) -> list[tuple[int, str]]:
    hits = []
    lines = path.read_text(encoding="utf-8").splitlines()
    in_docstring = False
    for i, line in enumerate(lines, start=1):
        stripped = line.strip()
        # Toggle docstring block tracking (triple-quote)
        if stripped.count('"""') % 2 == 1:
            in_docstring = not in_docstring
            # dòng có mở/đóng docstring vẫn có thể chứa text — kiểm luôn
        if stripped.startswith("#"):
            continue
        if in_docstring:
            continue
        if VN_CHAR_RE.search(line):
            hits.append((i, line.strip()))
    return hits


def main() -> int:
    total_hits = 0
    for f in sorted(WEB_DIR.glob("*.py")):
        hits = scan_py(f)
        if hits:
            print(f"\n=== {f.relative_to(ROOT)} ({len(hits)} dòng) ===", flush=True)
            for lineno, content in hits:
                print(f"  L{lineno}: {content[:180]}", flush=True)
            total_hits += len(hits)
    print(f"\n{'=' * 70}", flush=True)
    print(f"TỔNG (loại docstring/comment thuần): {total_hits} dòng", flush=True)
    print("=" * 70, flush=True)
    return 0 if total_hits == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
