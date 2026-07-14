"""Regression: QR có file thì vẫn gửi Telegram dù runner result fail.

Chạy: python3 test/check_telegram_notify_qr_even_result_fail.py
"""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def must(name: str, ok: bool) -> None:
    if not ok:
        raise AssertionError(name)
    print(f"[PASS] {name}", flush=True)


manager = read("web/manager.py")
server = read("web/server.py")
notify_block = server[server.find("async def notify_upi_job"):]

must(
    "manager đánh số QR trước khi xét result.ok",
    "if job.qr_path:\n                self._assign_qr_number(job)\n\n            if result.ok:" in manager,
)
must(
    "manager coi QR file là actionable success dù result fail",
    'elif job.qr_path:\n                job.status = "success"' in manager
    and "QR đã tạo dù result fail" in manager,
)
must(
    "manager không retry ngay khi đã có QR",
    "if not result.ok and not job.qr_path:" in manager,
)
must(
    "manager gửi Telegram khi có QR không phụ thuộc result.ok",
    "if job.qr_path:\n                await self._notify_telegram(job)" in manager,
)
must(
    "manager monitor plan khi job success từ QR file",
    'if job.status == "success":\n                self._schedule_plan_notify_monitor(job)' in manager,
)
must(
    "manual notify endpoint chỉ yêu cầu có QR",
    "if not job.qr_path:" in notify_block
    and "job chưa có QR" in notify_block
    and "job.status != \"success\"" not in notify_block,
)
must(
    "manual notify gửi kèm payment_link",
    "payment_link=job.payment_link" in notify_block,
)

print("[done] telegram QR notify no longer depends on result.ok", flush=True)
