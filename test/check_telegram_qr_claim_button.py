"""Verify QR Telegram notification có nút Nhận QR và callback polling.

Chạy: python3 test/check_telegram_qr_claim_button.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def check(name: str, ok: bool) -> None:
    if not ok:
        raise AssertionError(name)
    print(f"[PASS] {name}", flush=True)


def main() -> None:
    notifier = read("web/telegram_notifier.py")
    manager = read("web/manager.py")
    server = read("web/server.py")

    check("caption có Người nhận QR pending", "Người nhận QR:</b> Chưa có người nhận" in notifier)
    check("inline callback qrclaim exists", '"callback_data": f"qrclaim:{claim_token}"' in notifier)
    check("callback reads CallbackQuery.from", "cb.get(\"from\")" in notifier)
    check("claim stores Telegram user_id", '"claimed_by_user_id": None' in notifier and 'state["claimed_by_user_id"] = user.get("id")' in notifier)
    check("callback edits media caption", '"editMessageCaption"' in notifier)
    check("claim edit uses base caption", "state['base_caption']" in notifier)
    check("claim state stores base caption", '"base_caption": base_caption' in notifier)
    check("first claim locks in-memory state", 'if state.get("claimed_by")' in notifier)
    check("per-user scan counters exist", "_user_scan_counters" in notifier)
    check("scan result notifier exists", "notify_qr_scan_result" in notifier)
    check("scan result can pend before QR message", "pending: QR chưa gửi Telegram" in notifier)
    check("scan result can pend before claim", "pending: QR chưa có người nhận" in notifier)
    check("claim flushes pending result", "pending_result = state.get(\"pending_result\")" in notifier)
    check("QR registration preserves pending result", "previous_state = self._qr_claims.get(claim_token)" in notifier)
    check("scan result idempotent during send", "result_sending" in notifier)
    check("scan result says success/failure by assignee", "đã scan thành công" in notifier and "scan thất bại" in notifier)
    check("scan result replies to QR message", '"reply_to_message_id": str(state["message_id"])' in notifier)
    check("notify_upi_qr accepts claim_key", "claim_key: str | None = None" in notifier)
    check("manager passes job.id as claim_key", "claim_key=job.id" in manager)
    check("manager sends assigned scan result", "_notify_qr_scan_result" in manager)
    check("manager sends success result on Plus", "success=True" in manager)
    check("manager sends failed result on Free", "success=False" in manager)
    check("server starts Telegram polling", "telegram_notifier.start_polling" in server)
    check("server stops Telegram polling", "stop_polling()" in server)


if __name__ == "__main__":
    main()
