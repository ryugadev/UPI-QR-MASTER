"""Regression: UPI check_plan không được hạ Plus đã xác nhận về Free.

Chạy:
    .venv/bin/python test/check_upi_plan_no_downgrade.py
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import session_phase as sp  # noqa: E402
from web.manager import UpiJob, UpiJobManager  # noqa: E402


def main() -> int:
    async def fake_session(**kwargs):  # noqa: ARG001
        return {
            "accessToken": "tk",
            "expires": "2099-01-01T00:00:00Z",
            "account": {"planType": "free"},
        }

    async def fake_entitlement(**kwargs):  # noqa: ARG001
        return {"plan": "free", "is_plus": False}

    sp.fetch_session_via_http = fake_session
    sp.fetch_account_entitlement = fake_entitlement

    manager = UpiJobManager(max_concurrent=1)
    job = UpiJob(id="qr12", email="qr12@example.com", password="pw", secret="sec")
    job.status = "success"
    job.qr_number = 12
    job.qr_expires_at = int(time.time() - 60)
    job._session_cookies = [{"name": "x", "value": "y"}]
    job._access_token = "tk"
    previous = {
        "ok": True,
        "plan": "plus",
        "is_plus": True,
        "expires": None,
        "checked_at": int(time.time()) - 30,
        "error": None,
    }
    job.plan_check = previous
    manager.jobs[job.id] = job
    manager.order.append(job.id)
    manager._plus_cache[job.email.lower()] = {
        "plan": "plus",
        "verified_at": previous["checked_at"],
        "source": "check_plan",
        "active_proxy": None,
    }

    async def fail_notify(**kwargs):  # noqa: ARG001
        raise AssertionError("không được gửi not_done/plus khi ignore downgrade")

    manager._notify_plus_counter = fail_notify  # type: ignore[method-assign]

    result = asyncio.run(manager.check_plan(job.id))
    if result is not previous:
        print(f"[FAIL] expected previous plan_check object, got {result!r}", flush=True)
        return 1
    if job.plan_check is not previous or job.plan_check.get("is_plus") is not True:
        print(f"[FAIL] job.plan_check bị downgrade: {job.plan_check!r}", flush=True)
        return 1
    if job.email.lower() not in manager._plus_cache:
        print("[FAIL] plus cache bị xoá sau downgrade false", flush=True)
        return 1
    if not any("ignore downgrade" in line for line in job.log_lines):
        print(f"[FAIL] thiếu log ignore downgrade: {job.log_lines!r}", flush=True)
        return 1
    print("[PASS] QR đã Plus → check sau trả Free không downgrade/not_done", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
