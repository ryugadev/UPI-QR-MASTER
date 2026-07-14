"""Static smoke for browser OTP pending-code handling.

Run:
    .venv/bin/python test/check_browser_otp_pending_prefer_second.py
"""
from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BROWSER = ROOT / "browser_phase.py"


def _source() -> str:
    return BROWSER.read_text(encoding="utf-8")


def check_syntax() -> None:
    ast.parse(_source(), filename=str(BROWSER))
    print("[PASS] browser_phase.py AST parse")


def check_pending_log_before_resend() -> None:
    src = _source()
    required = [
        "if pending_codes:",
        "rejected HTTP ",
        "pending ",
        "\"code(s), thử code kế trước khi resend\"",
        "else:",
        "click Resend + poll code mới",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    pending_pos = src.index("code(s), thử code kế trước khi resend")
    resend_pos = src.index("click Resend + poll code mới")
    assert pending_pos < resend_pos, "pending branch must be checked before resend log"
    print("[PASS] wrong-code branch tries pending code before resend")


def check_prefer_second_first_batch() -> None:
    src = _source()
    required = [
        "otp_prefer_second_code_done = False",
        "not otp_prefer_second_code_done",
        "and not tried_codes",
        "and len(new_codes) >= 2",
        "preferred = new_codes.pop(1)",
        "new_codes.insert(0, preferred)",
        "ưu tiên submit mã thứ 2",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    print("[PASS] first multi-code batch prefers second OTP and keeps fallback")


def main() -> int:
    check_syntax()
    check_pending_log_before_resend()
    check_prefer_second_first_batch()
    print("[OK] browser OTP pending/prefer-second smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
