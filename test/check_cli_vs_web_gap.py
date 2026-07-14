"""Đối chiếu CLI signup vs Web POST /api/jobs → SignupRequest.

Mục tiêu: phát hiện các trường trong SignupRequest được Web set khác default nhưng
CLI dùng default → CLI có thể fail trong khi Web pass (hoặc ngược lại).

Test cases:
- TC-01: Cả CLI và Web đều dispatch qua `signup.run_signup`
- TC-02: Web `_build_icloud_v3_request` set `otp_timeout_seconds=300.0`
- TC-03: Web `_build_icloud_v3_request` set `otp_poll_interval_seconds=5.0`
- TC-04: Web `_build_icloud_v3_request` set `otp_resend_after_seconds=120.0`
- TC-05: CLI signup default `otp_timeout=180.0` (Typer Option)
- TC-06: CLI signup default `otp_interval=4.0` (Typer Option)
- TC-07: Model default `otp_resend_after_seconds=90.0`
- TC-08: Gap `otp_timeout`: CLI (180) < Web (300) — cần fix CLI khi provider=icloud_v3

Chạy: python3 test/check_cli_vs_web_gap.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

CLI = (ROOT / "cli.py").read_text(encoding="utf-8")
MAIL_MODES = (ROOT / "web" / "mail_modes.py").read_text(encoding="utf-8")
MODELS = (ROOT / "models.py").read_text(encoding="utf-8")


def _log(tc: str, name: str, passed: bool, detail: str = "") -> None:
    tag = "[PASS]" if passed else "[FAIL]"
    line = f"{tag} {tc} — {name}"
    if detail:
        line += f" :: {detail}"
    print(line, flush=True)


def check_tc01() -> bool:
    """Cả CLI và Web dispatch qua signup.run_signup."""
    cli_dispatch = "run_signup(request" in CLI
    # Web manager dispatch
    manager = (ROOT / "web" / "manager.py").read_text(encoding="utf-8")
    web_dispatch = "run_signup(" in manager
    ok = cli_dispatch and web_dispatch
    _log(
        "TC-01", "CLI + Web dispatch chung run_signup",
        ok, f"cli={cli_dispatch} web={web_dispatch}",
    )
    return ok


def check_tc02() -> bool:
    """Web set otp_timeout_seconds=300.0 cho iCloud v3."""
    m = re.search(
        r"_build_icloud_v3_request[\s\S]*?otp_timeout_seconds=(\d+\.?\d*)",
        MAIL_MODES,
    )
    if not m:
        _log("TC-02", "Web icloud_v3 otp_timeout=300", False, "regex miss")
        return False
    val = float(m.group(1))
    ok = val == 300.0
    _log("TC-02", "Web icloud_v3 otp_timeout=300", ok, f"got {val}")
    return ok


def check_tc03() -> bool:
    """Web set otp_poll_interval_seconds=5.0 cho iCloud v3."""
    m = re.search(
        r"_build_icloud_v3_request[\s\S]*?otp_poll_interval_seconds=(\d+\.?\d*)",
        MAIL_MODES,
    )
    if not m:
        _log("TC-03", "Web icloud_v3 poll_interval=5", False, "regex miss")
        return False
    val = float(m.group(1))
    ok = val == 5.0
    _log("TC-03", "Web icloud_v3 poll_interval=5", ok, f"got {val}")
    return ok


def check_tc04() -> bool:
    """Web set otp_resend_after_seconds=120.0 cho iCloud v3."""
    m = re.search(
        r"_build_icloud_v3_request[\s\S]*?otp_resend_after_seconds=(\d+\.?\d*)",
        MAIL_MODES,
    )
    if not m:
        _log("TC-04", "Web icloud_v3 resend_after=120", False, "regex miss")
        return False
    val = float(m.group(1))
    ok = val == 120.0
    _log("TC-04", "Web icloud_v3 resend_after=120", ok, f"got {val}")
    return ok


def check_tc05() -> bool:
    """CLI signup default otp_timeout=180.0."""
    m = re.search(
        r'otp_timeout:\s*float\s*=\s*typer\.Option\(\s*(\d+\.?\d*)',
        CLI,
    )
    if not m:
        _log("TC-05", "CLI default otp_timeout", False, "regex miss")
        return False
    val = float(m.group(1))
    _log("TC-05", "CLI default otp_timeout", val > 0, f"got {val}")
    return val > 0


def check_tc06() -> bool:
    """CLI signup default otp_interval=4.0."""
    m = re.search(
        r'otp_interval:\s*float\s*=\s*typer\.Option\(\s*(\d+\.?\d*)',
        CLI,
    )
    if not m:
        _log("TC-06", "CLI default otp_interval", False, "regex miss")
        return False
    val = float(m.group(1))
    _log("TC-06", "CLI default otp_interval", val > 0, f"got {val}")
    return val > 0


def check_tc07() -> bool:
    """Model default otp_resend_after_seconds=90.0."""
    m = re.search(
        r'otp_resend_after_seconds:\s*float\s*=\s*Field\(\s*'
        r'default=(\d+\.?\d*)',
        MODELS,
    )
    if not m:
        _log("TC-07", "Model default resend_after", False, "regex miss")
        return False
    val = float(m.group(1))
    _log("TC-07", "Model default resend_after", val > 0, f"got {val}")
    return val > 0


def check_tc08() -> bool:
    """Gap CRITICAL: CLI otp_timeout < Web otp_timeout cho iCloud v3.

    Với delay 10s mới thêm sau send/resend, tổng OTP flow có thể vượt 180s:
    10s (initial) + 60s (poll) + 10s (resend#1) + 60s + 10s (resend#2) + 60s = 210s.
    CLI 180s không đủ → cần fix.
    """
    m_cli = re.search(
        r'otp_timeout:\s*float\s*=\s*typer\.Option\(\s*(\d+\.?\d*)', CLI,
    )
    m_web = re.search(
        r"_build_icloud_v3_request[\s\S]*?otp_timeout_seconds=(\d+\.?\d*)",
        MAIL_MODES,
    )
    if not m_cli or not m_web:
        _log("TC-08", "Gap detection", False, "regex miss")
        return False
    cli_val = float(m_cli.group(1))
    web_val = float(m_web.group(1))
    gap_exists = cli_val < web_val
    # Test này báo cáo GAP hiện tại. Nếu FIXED (CLI = Web), thì gap_exists = False.
    # Để test PASS sau khi fix, ta test "CLI auto-align với Web khi provider=icloud_v3".
    has_align = (
        "otp_timeout = 300" in CLI or "otp_timeout=300.0" in CLI
    )
    _log(
        "TC-08", "Gap otp_timeout CLI vs Web",
        (not gap_exists) or has_align,
        f"cli={cli_val} web={web_val} align_logic={has_align}",
    )
    return (not gap_exists) or has_align


def main() -> int:
    print("=" * 74, flush=True)
    print("Check gap CLI vs Web signup — iCloud v3", flush=True)
    print("=" * 74, flush=True)

    results = [
        check_tc01(), check_tc02(), check_tc03(), check_tc04(),
        check_tc05(), check_tc06(), check_tc07(), check_tc08(),
    ]
    passed = sum(1 for r in results if r)
    total = len(results)
    print("=" * 74, flush=True)
    print(f"Result: {passed}/{total} passed", flush=True)
    print("=" * 74, flush=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
