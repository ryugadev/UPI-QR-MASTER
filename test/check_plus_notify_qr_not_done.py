from pathlib import Path
import ast


ROOT = Path(__file__).resolve().parents[1]
MANAGER = ROOT / "web" / "manager.py"
NOTIFIER = ROOT / "web" / "telegram_notifier.py"


for path in (MANAGER, NOTIFIER):
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

manager = MANAGER.read_text(encoding="utf-8")
notifier = NOTIFIER.read_text(encoding="utf-8")


checks = [
    (
        "notify_plus_counter nhận qr_number",
        "qr_number: int | None = None" in notifier,
    ),
    (
        "notify_plus_counter nhận status",
        'status: str = "plus"' in notifier,
    ),
    (
        "plus/not_done message có số QR",
        'Số QR: <b>#{int(qr_number)}</b>' in notifier,
    ),
    (
        "not_done message tồn tại",
        "Not done — chưa lên Plus" in notifier,
    ),
    (
        "manager gửi QR khi đã Plus",
        'status="plus"' in manager and "qr_number=job.qr_number" in manager,
    ),
    (
        "manager chỉ gửi not_done khi hết cửa sổ 5 phút",
        'status="not_done"' in manager
        and "_UPI_PLAN_NOTIFY_INTERVAL_SECONDS = 5.0" in manager
        and "_UPI_PLAN_NOTIFY_TIMEOUT_SECONDS = 300.0" in manager
        and "notify_due = bool(notify_deadline and time.time() >= notify_deadline)" in manager
        and "qr_expired_for_not_done" in manager
        and "time.time() >= float(job.qr_expires_at)" in manager
        and "job.plus_notify_status_sent is None" in manager
        and 'job.plus_notify_status_sent = "not_done"' in manager
        and 'job.plus_notify_status_sent = "plus"' in manager
        and "not_done_notified_qr_number" in manager,
    ),
]


for name, ok in checks:
    if not ok:
        raise AssertionError(name)
    print(f"[ok] {name}", flush=True)

print("[done] plus notify QR + not_done checks passed", flush=True)
