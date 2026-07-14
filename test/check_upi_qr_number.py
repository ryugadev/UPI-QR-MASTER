"""Smoke check hiển thị QR number trong UPI QR UI.

Chạy: python3 test/check_upi_qr_number.py
"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def _check_static_markers() -> None:
    index_html = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    upi_js = (ROOT / "web/static/upi.js").read_text(encoding="utf-8")
    style_css = (ROOT / "web/static/style.css").read_text(encoding="utf-8")
    required_html = [
        "upi-qr-modal-number",
        "QR:",
    ]
    required_js = [
        "modalNumber:   $('upi-qr-modal-number')",
        "const qrNumberBadge =",
        "Number.isInteger(j.qr_number)",
        "QR #${escHtml(String(j.qr_number))}",
        "const qrIndex = Number.isInteger(j.qr_number)",
        ": 0;",
    ]
    required_css = [
        ".upi-qr-number",
        "font-family: var(--font-mono)",
    ]
    missing = [needle for needle in required_html if needle not in index_html]
    missing += [needle for needle in required_js if needle not in upi_js]
    missing += [needle for needle in required_css if needle not in style_css]
    assert not missing, missing
    print("[PASS] QR number markers wired")


def main() -> int:
    _check_static_markers()
    print("[OK] UPI QR number smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
