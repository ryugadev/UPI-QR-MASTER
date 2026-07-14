"""Smoke check retry policy cho browser driver crash sau OTP.

Chạy: python3 test/check_browser_retry_after_otp_driver_dead.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _check_ast() -> None:
    for rel in ("browser_phase.py", "_browser_retry.py", "reg_hybrid/runner.py"):
        ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
    print("[PASS] AST parse retry files")


def _check_driver_dead_markers() -> None:
    from _browser_retry import is_driver_dead_error

    cases = [
        "Keyboard.type: Connection closed while reading from the driver",
        "Page.goto: Page crashed",
        "Target page, context or browser has been closed",
    ]
    for msg in cases:
        assert is_driver_dead_error(Exception(msg)), msg
    print("[PASS] driver-dead markers cover production errors")


def _check_browser_phase_policy() -> None:
    src = (ROOT / "browser_phase.py").read_text(encoding="utf-8")
    required = [
        'flow_progress = {"otp_secured": False}',
        "def _checkpoint(stage: str)",
        'if stage == "otp":',
        'flow_progress["otp_secured"] = True',
        "on_checkpoint=_checkpoint",
        "driver_dead = _is_driver_dead_error(exc)",
        'if flow_progress["otp_secured"] and not driver_dead:',
        "driver chết sau OTP",
        "không retry lỗi không phải driver-dead",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    forbidden = [
        "lỗi giữa flow (OTP đã gửi, không retry)",
        "không retry để tránh gửi OTP lần 2",
        "def _mark_otp_started()",
    ]
    present = [needle for needle in forbidden if needle in src]
    assert not present, present
    print("[PASS] browser_phase retry policy allows driver-dead after OTP")


def _check_hybrid_page_crashed_marker() -> None:
    src = (ROOT / "reg_hybrid/runner.py").read_text(encoding="utf-8")
    assert '"page crashed"' in src, "hybrid classifier missing page crashed marker"
    print("[PASS] hybrid classifier includes page crashed")


def main() -> int:
    _check_ast()
    _check_driver_dead_markers()
    _check_browser_phase_policy()
    _check_hybrid_page_crashed_marker()
    print("[OK] browser retry-after-OTP driver-dead smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
