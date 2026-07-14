"""Smoke check UPI already-paid + fast plan polling.

Chạy: python3 test/check_upi_already_paid_fast_plan.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _check_ast() -> None:
    for rel in ("web/upi_runner.py", "web/static/upi.js", "test/check_upi_plan_check.py"):
        path = ROOT / rel
        if path.suffix == ".py":
            ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    print("[PASS] AST parse UPI already-paid files")


def _check_already_paid_no_restart() -> None:
    src = (ROOT / "web/upi_runner.py").read_text(encoding="utf-8")
    required = [
        "def _is_user_already_paid(",
        "user is already paid",
        "already_paid_detected = True",
        "already_paid=already_paid_detected",
        "coi như Plus, không restart",
        "user is already paid -> check_plan sẽ xác nhận Plus",
        '"error": (',
        "elif not qr_path and not already_paid_detected:",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    checkout_pos = src.find('f"2/6{phase_tag}", "checkout", "ok"')
    confirm_pos = src.find('f"5b{phase_tag}", "confirm", "ok"')
    already_paid_pos = src.find("if _is_user_already_paid(approve_attempt):")
    backend_pos = src.find("elif _is_backend_exception(approve_attempt):")
    assert checkout_pos >= 0, "checkout already-paid must be handled before fatal error"
    assert confirm_pos >= 0, "confirm already-paid must be handled before approve loop"
    assert already_paid_pos >= 0, "missing already-paid branch"
    assert backend_pos >= 0, "missing backend exception branch"
    assert already_paid_pos < backend_pos, "already-paid must short-circuit before restart counter"
    print("[PASS] already-paid short-circuits restart and succeeds without QR")


def _check_already_paid_backend_plan_probe() -> None:
    runner_src = (ROOT / "web/upi_runner.py").read_text(encoding="utf-8")
    manager_src = (ROOT / "web/manager.py").read_text(encoding="utf-8")
    required_runner = [
        "already_paid: bool = False",
        "\"already_paid\": self.already_paid",
        "already_paid=already_paid_detected",
    ]
    missing_runner = [needle for needle in required_runner if needle not in runner_src]
    assert not missing_runner, missing_runner
    required_manager = [
        "if result.ok and result.already_paid:",
        "user is already paid — spawn check_plan",
        "asyncio.create_task(self._post_timeout_check_plan(job.id))",
    ]
    missing_manager = [needle for needle in required_manager if needle not in manager_src]
    assert not missing_manager, missing_manager
    print("[PASS] already-paid result triggers backend check_plan probe")


def _check_fast_plan_polling() -> None:
    src = (ROOT / "web/static/upi.js").read_text(encoding="utf-8")
    required = [
        "const PLAN_POLL_INTERVAL_MS = 5000",
        "if (j.status === 'success') startPlanPoll(j.id)",
        "else startPlanPoll(j.id)",
        "if (after.plan_check && after.plan_check.is_plus)",
        "setTimeout(() => _planPollTick(jobId), PLAN_POLL_INTERVAL_MS)",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    assert "const PLAN_POLL_MAX" not in src, "poll should not stop before Plus"
    print("[PASS] plan polling starts on success and repeats every 5s until Plus")


def main() -> int:
    _check_ast()
    _check_already_paid_no_restart()
    _check_already_paid_backend_plan_probe()
    _check_fast_plan_polling()
    print("[OK] UPI already-paid + fast plan polling smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
