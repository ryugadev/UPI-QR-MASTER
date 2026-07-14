"""Check các thay đổi tối ưu iCloud v3 (2026-07-04).

Test cases:
- TC-01: Frontend MODE_TAB_CONFIG.reg.cap = 2, defaultMode = 'multi'
- TC-02: web/server.py set_config clamp max_concurrent về 2 (không 30)
- TC-03: web/manager.py _MAX_CONCURRENT clamp [1, 2]
- TC-04: web/manager.py JobManager.set_max_concurrent [1, 2]
- TC-05: web/manager.py JobManager.apply_settings clamp reg.max_concurrent về 2
- TC-06: browser_phase.py có 4 chỗ sleep(10.0) sau Resend (chỗ Step A/B/stale/no-code)
- TC-07: browser_phase.py _handle_login_after_password có 10s wait sau send OTP
- TC-08: request_phase.py có 10s wait trước _acquire_fresh_otp lần đầu
- TC-09: request_phase.py có 10s wait sau resend OTP trong poll loop
- TC-10: session_phase.py có 10s wait sau /email-otp/send trước poll
- TC-11: db/repositories.py GIỮ NGUYÊN reg.max_concurrent [1, 30] (không phá session/link)
- TC-12: AST parse tất cả file .py sửa đổi

Chạy: python3 test/check_icloud_v3_optimize_20260704.py
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

APP_JS = (ROOT / "web" / "static" / "app.js").read_text(encoding="utf-8")
SERVER = (ROOT / "web" / "server.py").read_text(encoding="utf-8")
MANAGER = (ROOT / "web" / "manager.py").read_text(encoding="utf-8")
BROWSER = (ROOT / "browser_phase.py").read_text(encoding="utf-8")
REQUEST = (ROOT / "request_phase.py").read_text(encoding="utf-8")
SESSION = (ROOT / "session_phase.py").read_text(encoding="utf-8")
REPOS = (ROOT / "db" / "repositories.py").read_text(encoding="utf-8")


def _log(tc_id: str, name: str, passed: bool, detail: str = "") -> None:
    tag = "[PASS]" if passed else "[FAIL]"
    line = f"{tag} {tc_id} — {name}"
    if detail:
        line += f" :: {detail}"
    print(line, flush=True)


def check_tc01() -> bool:
    """FE MODE_TAB_CONFIG.reg cap=2, defaultMode='multi'."""
    m = re.search(
        r"reg:\s*\{\s*defaultMode:\s*['\"](\w+)['\"],\s*cap:\s*(\d+)\s*\}",
        APP_JS,
    )
    if not m:
        _log("TC-01", "FE reg cap+defaultMode", False, "regex miss")
        return False
    default_mode, cap = m.group(1), int(m.group(2))
    ok = default_mode == "multi" and cap == 2
    _log(
        "TC-01", "FE reg cap+defaultMode", ok,
        f"defaultMode={default_mode!r} cap={cap} (mong đợi 'multi' + 2)",
    )
    return ok


def check_tc02() -> bool:
    """web/server.py set_config (reg endpoint) clamp max_concurrent về 2.

    Chú ý: set_session_config vẫn dùng min(payload.max_concurrent, 30) — không
    được đổi. Chỉ check block set_config đầu tiên (reg).
    """
    # Bắt block set_config (reg) trước khi tới set_session_config.
    m_reg = re.search(
        r"max_concurrent_clamped[\s\S]*?max\(1,\s*min\(payload\.max_concurrent,\s*(\d+)\)\)",
        SERVER,
    )
    if not m_reg:
        _log("TC-02", "server set_config (reg) clamp 2", False, "regex miss")
        return False
    cap_reg = int(m_reg.group(1))
    # Session vẫn phải giữ 30.
    m_ses = re.search(
        r"# Silent clamp về \[1, 30\] \(Session max\)\.\s*"
        r"clamped\s*=\s*max\(1,\s*min\(payload\.max_concurrent,\s*(\d+)\)\)",
        SERVER,
    )
    cap_ses = int(m_ses.group(1)) if m_ses else 0
    ok = cap_reg == 2 and cap_ses == 30
    _log(
        "TC-02", "server set_config reg=2, session=30",
        ok, f"reg={cap_reg} session={cap_ses}",
    )
    return ok


def check_tc03() -> bool:
    """web/manager.py _MAX_CONCURRENT clamp [1, 2]."""
    m = re.search(
        r"_MAX_CONCURRENT\s*=\s*min\(max\(int\(_env\([^)]+\)\),\s*1\),\s*(\d+)\)",
        MANAGER,
    )
    if not m:
        _log("TC-03", "_MAX_CONCURRENT clamp", False, "regex miss")
        return False
    cap = int(m.group(1))
    ok = cap == 2
    _log("TC-03", "_MAX_CONCURRENT clamp", ok, f"cap={cap} (mong đợi 2)")
    return ok


def check_tc04() -> bool:
    """web/manager.py JobManager.set_max_concurrent [1, 2]."""
    # Chỉ block set_max_concurrent đầu tiên (JobManager). Sau nó là SessionJobManager.
    m = re.search(
        r"def set_max_concurrent\(self, n: int\) -> None:\s*"
        r"(?:#[^\n]*\n\s*)*"  # optional comments
        r"if n < 1 or n > (\d+):",
        MANAGER,
    )
    if not m:
        _log("TC-04", "JobManager set_max_concurrent [1,2]", False, "regex miss")
        return False
    cap = int(m.group(1))
    ok = cap == 2
    _log(
        "TC-04", "JobManager set_max_concurrent [1,2]", ok,
        f"cap={cap} (mong đợi 2)",
    )
    return ok


def check_tc05() -> bool:
    """JobManager.apply_settings clamp reg.max_concurrent về 2."""
    # Tìm block đầu tiên của "reg.max_concurrent" trong file (JobManager).
    # Nó phải clamp max về 2.
    m = re.search(
        r'if "reg\.max_concurrent" in settings:.*?self\._max\s*=\s*max\(1,\s*min\(val,\s*(\d+)\)\)',
        MANAGER,
        re.DOTALL,
    )
    if not m:
        _log(
            "TC-05", "JobManager apply_settings clamp 2", False,
            "regex miss (không tìm thấy clamp block)",
        )
        return False
    cap = int(m.group(1))
    ok = cap == 2
    _log("TC-05", "JobManager apply_settings clamp 2", ok, f"cap={cap}")
    return ok


def check_tc06() -> bool:
    """browser_phase.py có sleep(10.0) sau các Resend."""
    # Đếm số occurrences "chờ 10s sau Resend" hoặc "sleep(10.0)" sau click Resend.
    # 4 chỗ:
    #   Step A wrong code
    #   Step B stuck timeout
    #   In-loop stale
    #   In-loop no-code
    ten_s_after_resend = BROWSER.count(
        "chờ 10s sau Resend trước khi poll OTP (iCloud v3 relay delay)"
    )
    # Yêu cầu tối thiểu 4 occurrence
    ok = ten_s_after_resend >= 4
    _log(
        "TC-06", "browser_phase 4 chỗ sleep(10.0) sau Resend", ok,
        f"count={ten_s_after_resend} (mong đợi >= 4)",
    )
    return ok


def check_tc07() -> bool:
    """browser_phase.py _handle_login_after_password có 10s wait sau send OTP."""
    ok = "chờ 10s cho mail OTP về trước khi poll (iCloud v3 relay delay)" in BROWSER
    _log("TC-07", "browser login OTP 10s wait", ok, "")
    return ok


def check_tc08() -> bool:
    """request_phase.py có 10s wait trước _acquire_fresh_otp lần đầu."""
    ok = (
        "chờ 10s cho mail OTP về trước khi poll lần đầu (iCloud v3 relay delay)"
        in REQUEST
    )
    _log("TC-08", "request_phase initial OTP 10s wait", ok, "")
    return ok


def check_tc09() -> bool:
    """request_phase.py có 10s wait sau resend OTP trong poll loop."""
    ok = "chờ 10s sau Resend trước khi poll OTP (iCloud v3 relay delay)" in REQUEST
    _log("TC-09", "request_phase resend 10s wait", ok, "")
    return ok


def check_tc10() -> bool:
    """session_phase.py có 10s wait sau /email-otp/send."""
    ok = "chờ 10s cho mail về (iCloud v3 relay delay)" in SESSION
    _log("TC-10", "session_phase login OTP 10s wait", ok, "")
    return ok


def check_tc11() -> bool:
    """DB validator reg.max_concurrent giữ nguyên [1, 30]."""
    # Block cần vẫn có "must be in [1, 30]"
    ok = 'must be in [1, 30]' in REPOS and "reg.max_concurrent" in REPOS
    _log(
        "TC-11", "DB reg.max_concurrent giữ [1, 30]", ok,
        "(session/link vẫn share key này ở startup)",
    )
    return ok


def check_tc12() -> bool:
    """AST parse tất cả file .py sửa đổi."""
    files = [
        ROOT / "web" / "server.py",
        ROOT / "web" / "manager.py",
        ROOT / "browser_phase.py",
        ROOT / "request_phase.py",
        ROOT / "session_phase.py",
    ]
    all_ok = True
    for f in files:
        try:
            ast.parse(f.read_text(encoding="utf-8"))
            _log("TC-12", f"AST parse {f.name}", True)
        except SyntaxError as exc:
            _log("TC-12", f"AST parse {f.name}", False, f"{exc}")
            all_ok = False
    return all_ok


def main() -> int:
    print("=" * 70, flush=True)
    print("Check iCloud v3 optimize (2026-07-04)", flush=True)
    print("=" * 70, flush=True)

    results = [
        check_tc01(),
        check_tc02(),
        check_tc03(),
        check_tc04(),
        check_tc05(),
        check_tc06(),
        check_tc07(),
        check_tc08(),
        check_tc09(),
        check_tc10(),
        check_tc11(),
        check_tc12(),
    ]
    passed = sum(1 for r in results if r)
    total = len(results)
    print("=" * 70, flush=True)
    print(f"Result: {passed}/{total} passed", flush=True)
    print("=" * 70, flush=True)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
