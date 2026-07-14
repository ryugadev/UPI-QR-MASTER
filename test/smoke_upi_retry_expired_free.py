#!/usr/bin/env python3
"""Smoke test: UpiJobManager.retry_expired_free/manual retry behavior.

Free sau QR hết hạn được giữ nguyên với auto-run, nhưng user bấm retry thủ
công thì phải enqueue lại:

    TC-01: Mix nhiều trạng thái, chỉ expired+free được retry.
    TC-02: Empty jobs map → returns 0.
    TC-03: Cached Plus job (from_cache=True, is_plus=True) → bị skip.
    TC-04: QR chưa expired (qr_expires_at > now) → skip dù free.
    TC-05: plan_check.ok=False (check fail) → skip để khỏi retry sớm.
    TC-06: invalidated/revoked token errors là terminal retry errors.
    TC-07: QR hết hạn + verified Free retry được qua retry_job thủ công.
    TC-08: lỗi thường + verified Free vẫn auto retry qua Run until Plus.
    TC-09: timeout + verified Free vẫn được retry qua Retry Failed.
    TC-10: post-timeout check_plan Free vẫn retry khi Run until Plus bật.

Chạy:
    .venv/bin/python3 test/smoke_upi_retry_expired_free.py
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from web import manager as mgr_mod  # noqa: E402


def make_manager():
    m = mgr_mod.UpiJobManager(max_concurrent=1)
    m._ensure_workers = lambda: None  # type: ignore[method-assign]
    m._broadcast_job = lambda job: None  # type: ignore[method-assign]
    m._broadcast = lambda payload: None  # type: ignore[method-assign]
    return m


def add_job(m, *, email, status, qr_expires_at=None, plan_check=None):
    """Helper: tạo UpiJob trực tiếp, bypass parsing/queue."""
    import uuid
    jid = uuid.uuid4().hex[:12]
    job = mgr_mod.UpiJob(
        id=jid, email=email, password="pw", secret="sec",
        status=status,
        qr_expires_at=qr_expires_at,
        plan_check=plan_check,
        finished_at=time.time() if status == "success" else None,
    )
    m.jobs[jid] = job
    m.order.append(jid)
    return jid, job


def tc01_mixed_states_pick_only_match():
    m = make_manager()
    now = time.time()
    expired = int(now - 60)   # 1 phút trước
    future = int(now + 300)   # 5 phút sau

    # RETRY — user bấm retry Free thủ công.
    jid_a, _job_a = add_job(m, email="a@x.com", status="success",
                            qr_expires_at=expired,
                            plan_check={"ok": True, "is_plus": False, "plan": "free"})

    # RETRY — cùng pattern.
    jid_b, _job_b = add_job(m, email="b@x.com", status="success",
                            qr_expires_at=expired,
                            plan_check={"ok": True, "is_plus": False, "plan": "free"})

    # SKIP — đã lên Plus
    add_job(m, email="plus@x.com", status="success",
            qr_expires_at=expired,
            plan_check={"ok": True, "is_plus": True, "plan": "plus"})

    # SKIP — chưa expired
    add_job(m, email="future@x.com", status="success",
            qr_expires_at=future,
            plan_check={"ok": True, "is_plus": False, "plan": "free"})

    # SKIP — chưa check plan
    add_job(m, email="nocheck@x.com", status="success",
            qr_expires_at=expired,
            plan_check=None)

    # SKIP — status='error' (dùng Retry Failed thay)
    add_job(m, email="err@x.com", status="error",
            qr_expires_at=expired,
            plan_check={"ok": True, "is_plus": False})

    # Stub retry_job để không thực sự enqueue (test predicate, không test retry).
    retried_ids = []
    async def fake_retry(jid):
        retried_ids.append(jid)
        return True
    m.retry_job = fake_retry  # type: ignore[method-assign]

    n = asyncio.run(m.retry_expired_free())
    assert n == 2, f"expected 2 retried, got {n}"
    assert retried_ids == [jid_a, jid_b], f"expected only expired+free retry, got {retried_ids}"
    print("[PASS] TC-01 expired+free mix → retry only matches", flush=True)


def tc02_empty_jobs():
    m = make_manager()
    n = asyncio.run(m.retry_expired_free())
    assert n == 0
    print("[PASS] TC-02 empty jobs map → 0 retried", flush=True)


def tc03_cached_plus_skipped():
    m = make_manager()
    now = time.time()
    add_job(m, email="cached@x.com", status="success",
            qr_expires_at=int(now - 60),
            plan_check={"ok": True, "is_plus": True, "plan": "plus", "from_cache": True})

    n = asyncio.run(m.retry_expired_free())
    assert n == 0, f"cached Plus should be skipped, got {n}"
    print("[PASS] TC-03 cached Plus job (is_plus=True) → skipped", flush=True)


def tc04_qr_not_expired_skipped():
    m = make_manager()
    now = time.time()
    add_job(m, email="not-yet@x.com", status="success",
            qr_expires_at=int(now + 600),  # còn 10 phút
            plan_check={"ok": True, "is_plus": False})

    m.retry_job = lambda jid: asyncio.sleep(0, result=True)  # type: ignore[method-assign]
    n = asyncio.run(m.retry_expired_free())
    assert n == 0
    print("[PASS] TC-04 QR chưa expired → skipped (free nhưng còn hạn)", flush=True)


def tc05_plan_check_fail_skipped():
    m = make_manager()
    now = time.time()
    add_job(m, email="checkerr@x.com", status="success",
            qr_expires_at=int(now - 60),
            plan_check={"ok": False, "is_plus": False, "error": "session error"})

    n = asyncio.run(m.retry_expired_free())
    assert n == 0, "plan_check.ok=False → không retry vì chưa biết Plus thật"
    print("[PASS] TC-05 plan_check.ok=False → skipped (chưa verify được)", flush=True)


def tc06_invalidated_token_terminal_error():
    samples = [
        "checkout HTTP 401: token_invalidated",
        "checkout HTTP 401: token_revoked",
        "Encountered invalidated oauth token for user, failing request",
        "Your authentication token has been invalidated. Please try signing in again.",
    ]
    for sample in samples:
        assert mgr_mod._is_terminal_upi_retry_error(sample), sample
    print("[PASS] TC-06 invalidated/revoked token → terminal retry error", flush=True)


def tc07_expired_qr_verified_free_allows_manual_retry_job():
    m = make_manager()
    _jid, job = add_job(
        m,
        email="free@x.com",
        status="success",
        qr_expires_at=int(time.time() - 60),
        plan_check={"ok": True, "is_plus": False, "plan": "free"},
    )

    ok = asyncio.run(m.retry_job(job.id))
    assert ok is True, "manual retry_job should allow expired QR + verified Free"
    assert job.status == "queued", f"status should be queued, got {job.status}"
    assert job.plan_check is None, f"plan_check should reset, got {job.plan_check}"
    print("[PASS] TC-07 expired QR + verified Free → manual retry allowed", flush=True)


def tc08_error_verified_free_allows_run_until_plus():
    m = make_manager()
    m.set_run_until_plus(True)
    _jid, job = add_job(
        m,
        email="free-auto@x.com",
        status="error",
        plan_check={"ok": True, "is_plus": False, "plan": "free"},
    )

    retried: list[str] = []

    async def fake_retry(jid):
        retried.append(jid)
        return True

    m.retry_job = fake_retry  # type: ignore[method-assign]
    ok = asyncio.run(m._maybe_retry_until_plus(job, reason="test"))
    assert ok is True
    assert retried == [job.id], retried
    print("[PASS] TC-08 error + verified Free → Run until Plus retry", flush=True)


def tc09_timeout_verified_free_retry_failed_allowed():
    m = make_manager()
    _jid, job = add_job(
        m,
        email="timeout-free@x.com",
        status="error",
        plan_check={"ok": True, "is_plus": False, "plan": "free"},
    )
    job.error = "timeout 1800s exceeded"

    n = asyncio.run(m.retry_failed())
    assert n == 1, f"timeout+Free should be retried by Retry Failed, got {n}"
    assert job.status == "queued", f"status should be queued after retry, got {job.status}"
    print("[PASS] TC-09 timeout + verified Free → Retry Failed allowed", flush=True)


def tc10_post_timeout_check_plan_free_retries_run_until_plus():
    m = make_manager()
    m.set_run_until_plus(True)
    _jid, job = add_job(
        m,
        email="timeout-probe@x.com",
        status="error",
        plan_check=None,
    )
    job.error = "timeout 1800s exceeded"

    async def fake_check_plan(jid):
        assert jid == job.id
        job.plan_check = {"ok": True, "is_plus": False, "plan": "free"}
        return job.plan_check

    retried: list[str] = []

    async def fake_retry(jid):
        retried.append(jid)
        return True

    m.check_plan = fake_check_plan  # type: ignore[method-assign]
    m.retry_job = fake_retry  # type: ignore[method-assign]

    asyncio.run(m._post_timeout_check_plan(job.id, retry_if_not_plus=True))
    assert retried == [job.id], f"expected post-timeout retry, got {retried}"
    print("[PASS] TC-10 post-timeout Free + Run until Plus → retry", flush=True)


def main():
    tests = [
        tc01_mixed_states_pick_only_match,
        tc02_empty_jobs,
        tc03_cached_plus_skipped,
        tc04_qr_not_expired_skipped,
        tc05_plan_check_fail_skipped,
        tc06_invalidated_token_terminal_error,
        tc07_expired_qr_verified_free_allows_manual_retry_job,
        tc08_error_verified_free_allows_run_until_plus,
        tc09_timeout_verified_free_retry_failed_allowed,
        tc10_post_timeout_check_plan_free_retries_run_until_plus,
    ]
    failures = 0
    for tc in tests:
        try:
            tc()
        except AssertionError as exc:
            print(f"[FAIL] {tc.__name__} :: {exc}", flush=True)
            failures += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] {tc.__name__} :: {type(exc).__name__}: {exc}", flush=True)
            failures += 1
    print(
        f"\n{len(tests) - failures}/{len(tests)} passed"
        + (f" — {failures} failures" if failures else ""),
        flush=True,
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
