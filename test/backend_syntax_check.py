"""Smoke test: import chain của core/job_manager (task 8.3).

Verify:
1. `app.core.job_manager` import được (syntax + import chain hoạt động).
2. `PaymentFlowHandler` Protocol có method `get_max_concurrent_key`.
3. `JobManager` khởi tạo được với stub `settings`/`proxy_pool`/`sse` cực đơn
   giản (không chạy scheduler, không submit batch).
4. `register_handler` fail-fast khi handler thiếu contract.
5. `register_handler` fail-fast khi payment_method trùng.

KHÔNG chạy scheduler_loop, submit_batch, hay bất kỳ code async nào —
smoke này chỉ kiểm tra syntax + import + wiring cơ bản, KHÔNG phải unit
test đầy đủ (unit test sẽ nằm tại backend/tests/unit/test_job_manager.py
và được chạy trong phase test riêng).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Thêm backend/ vào sys.path để có thể import package `app`
BACKEND_ROOT = Path(__file__).resolve().parent.parent / "ideal_qr_tool" / "backend"
sys.path.insert(0, str(BACKEND_ROOT))


def _log(label: str, ok: bool, detail: str = "") -> None:
    tag = "PASS" if ok else "FAIL"
    line = f"[{tag}] {label}"
    if detail:
        line = f"{line} :: {detail}"
    print(line, flush=True)


def check_1_import_chain() -> None:
    from app.core import job_manager  # noqa: F401

    assert hasattr(job_manager, "JobManager"), "JobManager class missing"
    assert hasattr(job_manager, "BatchSubmitResult"), "BatchSubmitResult missing"
    assert hasattr(job_manager, "UnknownPaymentMethodError"), (
        "UnknownPaymentMethodError missing"
    )
    assert hasattr(job_manager, "HandlerContractError"), (
        "HandlerContractError missing"
    )


def check_2_protocol_has_get_max_concurrent_key() -> None:
    from app.core.payment_flow import PaymentFlowHandler

    assert hasattr(
        PaymentFlowHandler, "get_max_concurrent_key"
    ), "PaymentFlowHandler.get_max_concurrent_key missing"


def check_3_jobmanager_init() -> None:
    from app.core.job_manager import JobManager

    # Stub tối giản — không thực sự dùng đến trong test này (chỉ init).
    class _Stub:
        pass

    manager = JobManager(settings=_Stub(), proxy_pool=_Stub(), sse=_Stub())
    assert manager.current_max_concurrent == 1
    assert manager.list_jobs() == []
    assert manager.get_job("nope") is None
    assert manager.get_handler("nope") is None


def check_4_register_handler_missing_attr() -> None:
    from app.core.job_manager import HandlerContractError, JobManager

    class _Stub:
        pass

    manager = JobManager(settings=_Stub(), proxy_pool=_Stub(), sse=_Stub())

    class BadHandler:  # thiếu tất cả method của Protocol
        pass

    try:
        manager.register_handler("ideal", BadHandler())
    except HandlerContractError as ex:
        assert ex.payment_method == "ideal"
        assert ex.missing_attr in ("run", "parse_account_line", "get_max_concurrent_key")
        return
    raise AssertionError("Expected HandlerContractError, none raised")


def check_5_register_handler_duplicate() -> None:
    from app.core.errors import HandlerAlreadyRegisteredError
    from app.core.job_manager import JobManager

    class _Stub:
        pass

    manager = JobManager(settings=_Stub(), proxy_pool=_Stub(), sse=_Stub())

    class GoodHandler:
        async def run(self, job, proxy_lease):
            raise NotImplementedError

        def parse_account_line(self, line):
            raise NotImplementedError

        def get_max_concurrent_key(self):
            return "ideal.max_concurrent"

    manager.register_handler("ideal", GoodHandler())
    try:
        manager.register_handler("ideal", GoodHandler())
    except HandlerAlreadyRegisteredError as ex:
        assert ex.payment_method == "ideal"
        return
    raise AssertionError("Expected HandlerAlreadyRegisteredError, none raised")


CHECKS = [
    ("TC-01", "import chain of app.core.job_manager", check_1_import_chain),
    ("TC-02", "PaymentFlowHandler has get_max_concurrent_key", check_2_protocol_has_get_max_concurrent_key),
    ("TC-03", "JobManager __init__ + introspection defaults", check_3_jobmanager_init),
    ("TC-04", "register_handler fail-fast on missing contract", check_4_register_handler_missing_attr),
    ("TC-05", "register_handler fail-fast on duplicate payment_method", check_5_register_handler_duplicate),
]


def main() -> int:
    total = len(CHECKS)
    passed = 0
    failed_names: list[str] = []
    for index, (tc_id, label, fn) in enumerate(CHECKS, start=1):
        try:
            fn()
        except Exception as ex:  # noqa: BLE001 — smoke: catch-all để log toàn bộ
            _log(f"{tc_id} [{index}/{total}]", ok=False, detail=f"{label} :: {type(ex).__name__}: {ex}")
            failed_names.append(tc_id)
            continue
        _log(f"{tc_id} [{index}/{total}]", ok=True, detail=label)
        passed += 1

    print(f"\nSummary: {passed}/{total} passed", flush=True)
    if failed_names:
        print(f"Failed: {', '.join(failed_names)}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
