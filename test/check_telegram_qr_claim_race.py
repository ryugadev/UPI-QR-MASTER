"""Verify QR claim/result race: Plus result đến trước claim vẫn báo đúng người.

Chạy: python3 test/check_telegram_qr_claim_race.py
"""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_notifier_module():
    spec = importlib.util.spec_from_file_location(
        "telegram_notifier_isolated",
        ROOT / "web" / "telegram_notifier.py",
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load telegram_notifier.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def main_async() -> None:
    mod = load_notifier_module()
    notifier = mod.TelegramNotifier()
    notifier.apply_settings({
        "upi.notify_enabled": True,
        "telegram.bot_token": "123:ABC",
        "telegram.chat_id": "999",
    })

    calls: list[tuple[str, dict]] = []

    async def fake_call(_sess, method: str, *, data: dict, multipart=None):
        calls.append((method, dict(data)))
        return {"ok": True, "result": {}}

    notifier._call = fake_call

    claim_key = "jobqr9"
    token = mod._make_claim_token(claim_key)
    sent = await notifier.notify_qr_scan_result(
        claim_key=claim_key,
        email="scan9@example.com",
        qr_number=9,
        success=True,
        plan="plus",
    )
    assert sent is False
    assert notifier._qr_claims[token]["pending_result"]["success"] is True

    pending_result = notifier._qr_claims[token]["pending_result"]
    notifier._qr_claims[token] = {
        "chat_id": 999,
        "message_id": 9009,
        "base_caption": "QR #9",
        "claimed_by": None,
        "claimed_by_user_id": None,
        "claimed_by_username": None,
        "claimed_at": None,
        "result_status": None,
        "result_notified_at": None,
        "pending_result": pending_result,
    }
    await notifier._handle_callback_query(
        object(),
        {
            "id": "callback-9",
            "data": f"qrclaim:{token}",
            "from": {
                "id": 42,
                "first_name": "Nguyen",
                "last_name": "A",
                "username": "scan_a",
            },
            "message": {"message_id": 9009, "chat": {"id": 999}},
        },
    )

    send_messages = [data for method, data in calls if method == "sendMessage"]
    assert len(send_messages) == 1
    assert "Nguyen A" in send_messages[0]["text"]
    assert "@scan_a" in send_messages[0]["text"]
    assert "đã scan thành công" in send_messages[0]["text"]
    assert "Counter riêng: ✅ <b>1</b> · ❌ <b>0</b>" in send_messages[0]["text"]
    assert notifier._qr_claims[token]["result_status"] == "success"
    assert "pending_result" not in notifier._qr_claims[token]

    sent_again = await notifier.notify_qr_scan_result(
        claim_key=claim_key,
        email="scan9@example.com",
        qr_number=9,
        success=True,
        plan="plus",
    )
    assert sent_again is False
    assert len([data for method, data in calls if method == "sendMessage"]) == 1

    token_10 = mod._make_claim_token("jobqr10")
    notifier._qr_claims[token_10] = {
        "chat_id": 999,
        "message_id": 9010,
        "base_caption": "QR #10",
        "claimed_by": "Nguyen A — @scan_a",
        "claimed_by_user_id": 42,
        "claimed_by_username": "scan_a",
        "claimed_at": "00:00:00 01/01/2026",
        "result_status": None,
        "result_notified_at": None,
        "pending_result": None,
    }
    sent_failed = await notifier._send_claimed_qr_scan_result(
        object(),
        notifier._qr_claims[token_10],
        {
            "email": "scan10@example.com",
            "qr_number": 10,
            "success": False,
            "plan": "free",
            "reason": "QR expired nhưng plan vẫn Free",
        },
    )
    assert sent_failed is True
    last_text = [data for method, data in calls if method == "sendMessage"][-1]["text"]
    assert "scan thất bại" in last_text
    assert "Counter riêng: ✅ <b>1</b> · ❌ <b>1</b>" in last_text

    claim_key_11 = "jobqr11"
    token_11 = mod._make_claim_token(claim_key_11)
    sent_pending_failed = await notifier.notify_qr_scan_result(
        claim_key=claim_key_11,
        email="scan11@example.com",
        qr_number=11,
        success=False,
        plan="free",
        reason="QR expired nhưng plan vẫn Free",
    )
    assert sent_pending_failed is False
    assert notifier._qr_claims[token_11]["pending_result"]["success"] is False

    pending_failed = notifier._qr_claims[token_11]["pending_result"]
    notifier._qr_claims[token_11] = {
        "chat_id": 999,
        "message_id": 9011,
        "base_caption": "QR #11",
        "claimed_by": None,
        "claimed_by_user_id": None,
        "claimed_by_username": None,
        "claimed_at": None,
        "result_status": None,
        "result_notified_at": None,
        "pending_result": pending_failed,
    }
    await notifier._handle_callback_query(
        object(),
        {
            "id": "callback-11",
            "data": f"qrclaim:{token_11}",
            "from": {
                "id": 43,
                "first_name": "Tran",
                "last_name": "B",
                "username": "scan_b",
            },
            "message": {"message_id": 9011, "chat": {"id": 999}},
        },
    )
    failed_after_claim = [data for method, data in calls if method == "sendMessage"][-1]["text"]
    assert "Tran B" in failed_after_claim
    assert "scan thất bại" in failed_after_claim
    assert "Counter riêng: ✅ <b>0</b> · ❌ <b>1</b>" in failed_after_claim


def main() -> None:
    asyncio.run(main_async())
    print("[PASS] Telegram QR claim/result race handled", flush=True)


if __name__ == "__main__":
    main()
