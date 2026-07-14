"""Regression: UPI Plus/Not done Telegram notify is terminal once per job.

Run:
    .venv/bin/python test/check_plus_notify_once_window.py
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


ENTITLEMENT = {"plan": "free", "is_plus": False}


async def fake_session(**kwargs):  # noqa: ARG001
    return {
        "accessToken": "tk",
        "expires": "2099-01-01T00:00:00Z",
        "account": {"planType": "free"},
    }


async def fake_entitlement(**kwargs):  # noqa: ARG001
    return dict(ENTITLEMENT)


def make_job(job_id: str, email: str) -> UpiJob:
    job = UpiJob(id=job_id, email=email, password="pw", secret="sec")
    job.status = "success"
    job.finished_at = time.time()
    job.qr_number = 7
    job.qr_path = "/tmp/fake.png"
    job.qr_expires_at = int(time.time() - 60)
    job._session_cookies = [{"name": "x", "value": "y"}]
    job._access_token = "tk"
    return job


async def run_checks() -> None:
    sp.fetch_session_via_http = fake_session
    sp.fetch_account_entitlement = fake_entitlement

    manager = UpiJobManager(max_concurrent=1)
    calls: list[dict] = []

    async def record_notify(**kwargs):
        calls.append(kwargs)
        return True

    manager._notify_plus_counter = record_notify  # type: ignore[method-assign]

    free_job = make_job("free", "free@example.com")
    free_job.plus_notify_deadline_at = time.time() + 60
    manager.jobs[free_job.id] = free_job
    manager.order.append(free_job.id)

    await manager.check_plan(free_job.id)
    await manager.check_plan(free_job.id)
    assert calls == [], f"not_done gửi trước deadline: {calls!r}"

    free_job.plus_notify_deadline_at = time.time() - 1
    await manager.check_plan(free_job.id)
    await manager.check_plan(free_job.id)
    not_done_calls = [c for c in calls if c.get("status") == "not_done"]
    assert len(not_done_calls) == 1, f"not_done phải gửi đúng 1 lần: {calls!r}"
    assert free_job.plus_notify_status_sent == "not_done"

    not_expired_job = make_job("free-open-qr", "free-open@example.com")
    not_expired_job.qr_number = 8
    not_expired_job.qr_expires_at = int(time.time() + 240)
    not_expired_job.plus_notify_deadline_at = time.time() - 1
    manager.jobs[not_expired_job.id] = not_expired_job
    manager.order.append(not_expired_job.id)

    before = len(calls)
    await manager.check_plan(not_expired_job.id)
    await manager.check_plan(not_expired_job.id)
    assert len(calls) == before, "không được gửi not_done khi QR còn hạn"
    assert not_expired_job.plus_notify_status_sent is None

    unknown_expiry_job = make_job("free-unknown-qr", "free-unknown@example.com")
    unknown_expiry_job.qr_number = 9
    unknown_expiry_job.qr_expires_at = None
    unknown_expiry_job.plus_notify_deadline_at = time.time() - 1
    manager.jobs[unknown_expiry_job.id] = unknown_expiry_job
    manager.order.append(unknown_expiry_job.id)

    before = len(calls)
    await manager.check_plan(unknown_expiry_job.id)
    await manager.check_plan(unknown_expiry_job.id)
    assert len(calls) == before, "không được gửi not_done khi chưa biết QR expires_at"
    assert unknown_expiry_job.plus_notify_status_sent is None

    long_lived_job = make_job("free-long-qr", "free-long@example.com")
    long_lived_job.finished_at = time.time() - 600
    long_lived_job.qr_expires_at = int(time.time() + 240)
    deadline = manager._ensure_plan_notify_deadline(long_lived_job)
    assert deadline >= long_lived_job.qr_expires_at, (
        "deadline not_done không được nhỏ hơn qr_expires_at"
    )

    ENTITLEMENT.update({"plan": "plus", "is_plus": True})
    plus_job = make_job("plus", "plus@example.com")
    plus_job.plus_notify_deadline_at = time.time() + 60
    manager.jobs[plus_job.id] = plus_job
    manager.order.append(plus_job.id)

    await manager.check_plan(plus_job.id)
    await manager.check_plan(plus_job.id)
    plus_calls = [c for c in calls if c.get("status") == "plus"]
    assert len(plus_calls) == 1, f"plus phải gửi đúng 1 lần: {calls!r}"
    assert plus_job.plus_notify_status_sent == "plus"


def main() -> int:
    asyncio.run(run_checks())
    print("[PASS] Plus/Not done notify once + QR expiry deadline guard", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
