"""Telegram notifier — gửi QR UPI + thông tin account qua Telegram Bot API.

Single source of truth cho config là Settings Store (`telegram.bot_token`,
`telegram.chat_id`, `upi.notify_enabled`). Notifier hydrate qua `apply_settings`
lúc startup và cập nhật live qua setters (write-through ở endpoint).

Flow khi 1 job UPI success + có QR:
    1. sendPhoto (PNG) / sendDocument (SVG) — caption gồm amount + thời điểm
       hết hạn theo giờ VN (Asia/Ho_Chi_Minh) và Ấn Độ (Asia/Kolkata).
    2. sendMessage reply vào tin trên — nội dung `email|password|secret` để
       dạng spoiler (tap mới hiện) tránh lộ khi lướt nhanh.

Dùng curl_cffi.AsyncSession (đồng nhất với phần còn lại của repo). Fail-fast,
không nuốt lỗi: trả dict kết quả + raise TelegramNotifyError khi gửi fail để
caller (UpiJobManager) log vào job.
"""
from __future__ import annotations

import asyncio
import html
import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

LogFn = Callable[[str], None]

_API_BASE = "https://api.telegram.org/bot{token}/{method}"
_TZ_VN = ZoneInfo("Asia/Ho_Chi_Minh")
_TZ_IN = ZoneInfo("Asia/Kolkata")
_TIME_FMT = "%H:%M:%S %d/%m/%Y"

# Format đồng nhất với upi_runner: "[tg]   label[16ch] icon  detail"
_TG_LABEL_WIDTH = 16


def _tg_line(label: str, icon: str, detail: str = "") -> str:
    line = f"[tg]   {label.ljust(_TG_LABEL_WIDTH)}{icon}"
    if detail:
        line += f"  {detail}"
    return line


class TelegramNotifyError(Exception):
    """Gửi Telegram thất bại (HTTP non-200 hoặc API ok=false)."""


def _fmt_amount(amount: int) -> str:
    if not amount:
        return "-"
    return f"₹{amount / 100:.2f}"


def _fmt_expiry(expires_at: int | None) -> str:
    """Format expiry for VN + IN timezones, one line each. None → 'unknown'."""
    if not expires_at:
        return "Expires: unknown"
    vn = datetime.fromtimestamp(expires_at, _TZ_VN).strftime(_TIME_FMT)
    inn = datetime.fromtimestamp(expires_at, _TZ_IN).strftime(_TIME_FMT)
    return f"Expires: {vn} VN\nExpired: {inn} IN"


def _mask_email(email: str | None) -> str:
    """Ẩn email cho hiển thị Telegram: giữ alias trừ 3 ký tự cuối + ẩn domain trừ TLD.

    Ví dụ: ``lantrinh1xyz@hotmail.com`` → ``lantrinh1***@****.com``.
    Alias có ≤ 3 ký tự → toàn bộ thay bằng ``***``.
    Domain không có dot/TLD → thay bằng ``****``.
    Email rỗng / không hợp lệ → ``***@****``.
    """
    if not email or "@" not in email:
        return "***@****"
    local, _, domain = email.partition("@")
    if not local:
        masked_local = "***"
    elif len(local) <= 3:
        masked_local = "***"
    else:
        masked_local = local[:-3] + "***"

    dot = domain.rfind(".")
    if dot <= 0 or dot == len(domain) - 1:
        masked_domain = "****"
    else:
        masked_domain = "****" + domain[dot:]

    return f"{masked_local}@{masked_domain}"


def _make_claim_token(claim_key: str | None) -> str:
    """Token ngắn cho callback_data (Telegram giới hạn 64 byte)."""
    if claim_key:
        cleaned = "".join(ch for ch in str(claim_key) if ch.isalnum() or ch in "-_")
        if 6 <= len(cleaned) <= 40:
            return cleaned
    return secrets.token_urlsafe(10)


def _telegram_user_display(user: dict[str, Any]) -> str:
    user_id = user.get("id")
    first = str(user.get("first_name") or "").strip()
    last = str(user.get("last_name") or "").strip()
    username = str(user.get("username") or "").strip()
    name = " ".join(part for part in (first, last) if part).strip()
    if name and username:
        return f"{name} — @{username}"
    if name:
        return name
    if username:
        return f"@{username}"
    return f"id{user_id}" if user_id else "unknown"


class TelegramNotifier:
    """Quản lý config + gửi thông báo Telegram. Singleton qua get_telegram_notifier()."""

    def __init__(self) -> None:
        self._enabled: bool = False
        self._bot_token: str | None = None
        self._chat_id: str | None = None
        self._poll_task: asyncio.Task | None = None
        self._poll_offset: int = 0
        self._qr_claims: dict[str, dict[str, Any]] = {}
        self._user_scan_counters: dict[str, dict[str, Any]] = {}

    # ── Config ──────────────────────────────────────────────────────────
    def apply_settings(self, settings: dict[str, Any]) -> None:
        """Hydrate từ settings dict lúc startup. Chỉ set khi key có mặt."""
        if "upi.notify_enabled" in settings:
            self._enabled = bool(settings["upi.notify_enabled"])
        if "telegram.bot_token" in settings:
            token = settings["telegram.bot_token"]
            self._bot_token = token.strip() if isinstance(token, str) and token.strip() else None
        if "telegram.chat_id" in settings:
            chat = settings["telegram.chat_id"]
            self._chat_id = chat.strip() if isinstance(chat, str) and chat.strip() else None

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def set_credentials(self, bot_token: str | None, chat_id: str | None) -> None:
        next_token = bot_token.strip() if isinstance(bot_token, str) and bot_token.strip() else None
        next_chat = chat_id.strip() if isinstance(chat_id, str) and chat_id.strip() else None
        changed = next_token != self._bot_token or next_chat != self._chat_id
        if changed:
            self.stop_polling()
            self._qr_claims.clear()
            self._user_scan_counters.clear()
            self._poll_offset = 0
        self._bot_token = next_token
        self._chat_id = next_chat

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def configured(self) -> bool:
        return bool(self._bot_token and self._chat_id)

    @property
    def bot_token(self) -> str | None:
        return self._bot_token

    @property
    def chat_id(self) -> str | None:
        return self._chat_id

    # ── Telegram API ────────────────────────────────────────────────────
    async def _call(self, sess: Any, method: str, *, data: dict[str, Any],
                    multipart: Any | None = None) -> dict[str, Any]:
        """Gọi 1 method Telegram Bot API.

        ``data``: dict text fields (chat_id, caption, parse_mode, text, ...).
        ``multipart``: ``curl_cffi.CurlMime`` instance khi gửi kèm file
            (sendPhoto/sendDocument). Khi multipart != None, phải gắn cả text
            fields vào multipart luôn — curl_cffi không cho dùng đồng thời
            ``data`` + ``multipart``. Caller phụ trách chuyện này; method này
            chỉ nhận MỘT trong hai.
        """
        url = _API_BASE.format(token=self._bot_token, method=method)
        if multipart is not None:
            resp = await sess.post(url, multipart=multipart, timeout=30)
        else:
            resp = await sess.post(url, data=data, timeout=30)
        try:
            payload = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise TelegramNotifyError(
                f"{method} HTTP {resp.status_code}: non-JSON response"
            ) from exc
        if resp.status_code != 200 or not payload.get("ok"):
            desc = payload.get("description") if isinstance(payload, dict) else None
            raise TelegramNotifyError(
                f"{method} failed: HTTP {resp.status_code} {desc or payload}"
            )
        return payload

    def start_polling(self, *, log: LogFn | None = None) -> bool:
        """Bật long-poll callback cho nút Nhận QR.

        Web notifier trước đây chỉ gửi 1 chiều. Nút inline cần bot tự đọc
        `callback_query`, nên chạy 1 task polling trong process web. Nếu cùng
        bot token đang dùng webhook/getUpdates ở process khác, Telegram sẽ trả
        conflict; task log rồi retry.
        """
        if not self.configured:
            if log:
                log(_tg_line("claim", "—", "poll skip: chưa cấu hình Telegram"))
            return False
        if self._poll_task and not self._poll_task.done():
            return True
        self._poll_task = asyncio.create_task(self._poll_updates_loop(log=log))
        return True

    def stop_polling(self) -> None:
        task = self._poll_task
        if task and not task.done():
            task.cancel()
        self._poll_task = None

    async def _poll_updates_loop(self, *, log: LogFn | None = None) -> None:
        from curl_cffi.requests import AsyncSession

        def _log(msg: str) -> None:
            if log:
                log(msg)

        _log(_tg_line("claim", "✓", "polling callback_query"))
        async with AsyncSession() as sess:
            while self.configured:
                try:
                    payload = await self._call(
                        sess,
                        "getUpdates",
                        data={
                            "offset": self._poll_offset,
                            "timeout": 25,
                            "allowed_updates": json.dumps(["callback_query"]),
                        },
                    )
                    updates = payload.get("result") if isinstance(payload, dict) else []
                    if not isinstance(updates, list):
                        updates = []
                    for update in updates:
                        update_id = update.get("update_id")
                        if isinstance(update_id, int):
                            self._poll_offset = max(self._poll_offset, update_id + 1)
                        cb = update.get("callback_query") if isinstance(update, dict) else None
                        if isinstance(cb, dict):
                            await self._handle_callback_query(sess, cb)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    _log(_tg_line("claim", "✗", f"poll fail: {exc}"))
                    await asyncio.sleep(5)

    async def _handle_callback_query(self, sess: Any, cb: dict[str, Any]) -> None:
        data = cb.get("data")
        cb_id = cb.get("id")
        if not isinstance(data, str) or not data.startswith("qrclaim:"):
            if isinstance(cb_id, str):
                await self._answer_callback(sess, cb_id, None)
            return
        token = data.split(":", 1)[1]
        state = self._qr_claims.get(token)
        if not state:
            if isinstance(cb_id, str):
                await self._answer_callback(sess, cb_id, "QR này không còn trong phiên bot hiện tại.")
            return
        user = cb.get("from") if isinstance(cb.get("from"), dict) else {}
        message = cb.get("message") if isinstance(cb.get("message"), dict) else {}
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        msg_chat_id = chat.get("id")
        msg_id = message.get("message_id")
        if msg_chat_id != state.get("chat_id") or msg_id != state.get("message_id"):
            if isinstance(cb_id, str):
                await self._answer_callback(sess, cb_id, "Tin QR không khớp.")
            return
        if state.get("claimed_by"):
            if isinstance(cb_id, str):
                await self._answer_callback(
                    sess,
                    cb_id,
                    f"QR này đã có người nhận: {state['claimed_by']}",
                )
            return

        claimed_by = _telegram_user_display(user)
        claimed_at = datetime.now(_TZ_VN).strftime("%H:%M:%S %d/%m/%Y")
        caption = (
            f"{state['base_caption']}\n"
            f"👤 <b>Người nhận QR:</b> {html.escape(claimed_by)}\n"
            f"🕒 <b>Nhận lúc:</b> {html.escape(claimed_at)} VN"
        )
        await self._call(
            sess,
            "editMessageCaption",
            data={
                "chat_id": str(state["chat_id"]),
                "message_id": str(state["message_id"]),
                "caption": caption,
                "parse_mode": "HTML",
                "reply_markup": json.dumps({"inline_keyboard": []}),
            },
        )
        state["claimed_by"] = claimed_by
        state["claimed_by_user_id"] = user.get("id")
        state["claimed_by_username"] = user.get("username")
        state["claimed_at"] = claimed_at
        if isinstance(cb_id, str):
            await self._answer_callback(sess, cb_id, "Đã nhận QR.")
        pending_result = state.get("pending_result")
        if isinstance(pending_result, dict):
            await self._send_claimed_qr_scan_result(sess, state, pending_result)

    async def _answer_callback(self, sess: Any, callback_id: str, text: str | None) -> None:
        data: dict[str, Any] = {"callback_query_id": callback_id}
        if text:
            data["text"] = text
        await self._call(sess, "answerCallbackQuery", data=data)

    async def send_test(self, *, log: LogFn | None = None) -> dict[str, Any]:
        """Send a test message to verify token + chat_id."""
        if not self.configured:
            raise TelegramNotifyError("bot_token/chat_id not configured")
        from curl_cffi.requests import AsyncSession

        text = (
            "✅ <b>gpt_signup_hybrid</b> — Telegram connected.\n"
            f"<i>{datetime.now(_TZ_VN).strftime(_TIME_FMT)} (VN)</i>"
        )
        async with AsyncSession() as sess:
            payload = await self._call(
                sess, "sendMessage",
                data={"chat_id": self._chat_id, "text": text, "parse_mode": "HTML"},
            )
        if log:
            log(_tg_line("test", "✓", "sendMessage OK"))
        return payload

    async def notify_plus_counter(
        self,
        *,
        count: int,
        email: str | None = None,
        qr_number: int | None = None,
        status: str = "plus",
        plan: str | None = None,
        reason: str | None = None,
        reset: bool = False,
    ) -> bool:
        """Gửi trạng thái Plus/Not done kèm bộ đếm phiên UPI hiện tại."""
        if not self._enabled or not self.configured:
            return False
        if status not in {"plus", "not_done"}:
            raise ValueError("status phải là 'plus' hoặc 'not_done'")
        from curl_cffi.requests import AsyncSession

        if reset:
            text = (
                "🔄 <b>UPI session counter</b>\n"
                "Plus counter và QR Number đã reset về <b>0</b>."
            )
        else:
            masked = _mask_email(email) if email else "***@****"
            qr_line = (
                f"Số QR: <b>#{int(qr_number)}</b>\n"
                if qr_number is not None
                else ""
            )
            if status == "not_done":
                plan_line = (
                    f"\nPlan: <code>{html.escape(plan)}</code>"
                    if plan
                    else ""
                )
                reason_line = (
                    f"\nLý do: {html.escape(reason)}"
                    if reason
                    else ""
                )
                text = (
                    "⚠️ <b>Not done — chưa lên Plus</b>\n"
                    f"{qr_line}"
                    f"Email: <code>{html.escape(masked)}</code>\n"
                    f"Tổng Plus phiên này: <b>{int(count)}</b>"
                    f"{plan_line}"
                    f"{reason_line}"
                )
            else:
                text = (
                    "✅ <b>Account đã lên Plus</b>\n"
                    f"{qr_line}"
                    f"Email: <code>{html.escape(masked)}</code>\n"
                    f"Tổng phiên này: <b>{int(count)}</b>"
                )
        async with AsyncSession() as sess:
            await self._call(
                sess,
                "sendMessage",
                data={"chat_id": self._chat_id, "text": text, "parse_mode": "HTML"},
            )
        if reset:
            self._user_scan_counters.clear()
        return True

    async def notify_qr_scan_result(
        self,
        *,
        claim_key: str,
        email: str | None = None,
        qr_number: int | None = None,
        success: bool,
        plan: str | None = None,
        reason: str | None = None,
        log: LogFn | None = None,
    ) -> bool:
        """Báo kết quả QR cho đúng người đã bấm Nhận QR + counter riêng/user."""
        def _log(msg: str) -> None:
            if log:
                log(msg)

        if not self._enabled or not self.configured:
            return False
        token = _make_claim_token(claim_key)
        result_data = {
            "email": email,
            "qr_number": qr_number,
            "success": success,
            "plan": plan,
            "reason": reason,
        }
        state = self._qr_claims.get(token)
        if not state:
            self._qr_claims[token] = {"pending_result": result_data}
            _log(_tg_line("scan-result", "—", "pending: QR chưa gửi Telegram"))
            return False
        if not state.get("claimed_by"):
            state["pending_result"] = result_data
            _log(_tg_line("scan-result", "—", "pending: QR chưa có người nhận"))
            return False
        if state.get("result_status"):
            _log(_tg_line("scan-result", "—", "skip: kết quả QR đã gửi"))
            return False

        from curl_cffi.requests import AsyncSession

        async with AsyncSession() as sess:
            sent = await self._send_claimed_qr_scan_result(sess, state, result_data)
        if sent:
            _log(_tg_line("scan-result", "✓", "thành công" if success else "thất bại"))
        return sent

    async def _send_claimed_qr_scan_result(
        self,
        sess: Any,
        state: dict[str, Any],
        result_data: dict[str, Any],
    ) -> bool:
        """Gửi result cho QR đã claim. Idempotent qua state result_status."""
        if state.get("result_status") or state.get("result_sending"):
            return False
        if not state.get("claimed_by"):
            state["pending_result"] = result_data
            return False
        state["result_sending"] = True
        success = bool(result_data.get("success"))
        email = result_data.get("email") if isinstance(result_data.get("email"), str) else None
        qr_number = result_data.get("qr_number")
        plan = result_data.get("plan") if isinstance(result_data.get("plan"), str) else None
        reason = result_data.get("reason") if isinstance(result_data.get("reason"), str) else None
        user_id = state.get("claimed_by_user_id")
        counter_key = str(user_id) if user_id is not None else str(state["claimed_by"])
        counter = self._user_scan_counters.setdefault(
            counter_key,
            {
                "display": state["claimed_by"],
                "success": 0,
                "failed": 0,
            },
        )
        current_success = int(counter.get("success") or 0)
        current_failed = int(counter.get("failed") or 0)
        if success:
            next_success = current_success + 1
            next_failed = current_failed
            status_line = f"✅ <b>{html.escape(state['claimed_by'])} đã scan thành công</b>"
        else:
            next_success = current_success
            next_failed = current_failed + 1
            status_line = f"❌ <b>{html.escape(state['claimed_by'])} scan thất bại</b>"

        qr_line = (
            f"QR: <b>#{int(qr_number)}</b>\n"
            if qr_number is not None
            else ""
        )
        plan_line = f"\nPlan: <code>{html.escape(plan)}</code>" if plan else ""
        reason_line = f"\nLý do: {html.escape(reason)}" if reason else ""
        text = (
            f"{status_line}\n"
            f"{qr_line}"
            f"Email: <code>{html.escape(_mask_email(email))}</code>\n"
            f"Counter riêng: ✅ <b>{next_success}</b> · "
            f"❌ <b>{next_failed}</b>"
            f"{plan_line}"
            f"{reason_line}"
        )

        data = {
            "chat_id": str(state["chat_id"]),
            "text": text,
            "parse_mode": "HTML",
            "reply_to_message_id": str(state["message_id"]),
        }
        try:
            await self._call(sess, "sendMessage", data=data)
            counter["display"] = state["claimed_by"]
            counter["success"] = next_success
            counter["failed"] = next_failed
            state["result_status"] = "success" if success else "failed"
            state["result_notified_at"] = datetime.now(_TZ_VN).strftime(_TIME_FMT)
            state.pop("pending_result", None)
            return True
        finally:
            state.pop("result_sending", None)

    async def notify_upi_qr(
        self,
        *,
        email: str,
        password: str,
        secret: str | None,
        amount: int,
        qr_path: str | None,
        qr_expires_at: int | None,
        checkout_session: str | None = None,
        return_url: str | None = None,
        payment_link: str | None = None,
        qr_number: int | None = None,
        claim_key: str | None = None,
        log: LogFn | None = None,
    ) -> bool:
        """Gửi QR (caption gồm email masked + thời điểm hết hạn). Combo reply
        hiện đang DISABLED (xem comment block trong body) — caller chỉ nhận
        ảnh QR, copy combo lấy từ Output pane trên web UI.

        Returns:
            True nếu đã gửi; False nếu skip (tắt toggle / chưa cấu hình / không có QR).
        Raises:
            TelegramNotifyError nếu gửi thất bại.
        """
        def _log(msg: str) -> None:
            if log:
                log(msg)

        if not self._enabled:
            return False
        if not self.configured:
            _log(_tg_line("skip", "—", "bot_token/chat_id not configured"))
            return False
        if not qr_path:
            _log(_tg_line("skip", "—", "job has no QR file"))
            return False
        path = Path(qr_path)
        if not path.exists():
            _log(_tg_line("skip", "—", f"QR file does not exist: {path.name}"))
            return False

        is_svg = path.suffix.lower() == ".svg"
        # Caption gọn: tiêu đề + email masked + 2 dòng hết hạn (VN/IN). Bỏ
        # amount/checkout — combo đầy đủ ở tin reply (code block tap-to-copy).
        caption_lines = [
            (
                f"🟢 <b>QR #{int(qr_number)} — UPI ChatGPT Plus (IN)</b>"
                if qr_number is not None
                else "🟢 <b>UPI QR — ChatGPT Plus (IN)</b>"
            ),
            f"Email: {html.escape(_mask_email(email))}",
            _fmt_expiry(qr_expires_at),
        ]
        # Link thanh toán hosted (payments.stripe.com/upi/instructions/...) —
        # mở ra trang QR + nút mở app UPI. Hữu ích khi user trả bằng điện thoại.
        if payment_link:
            caption_lines.append(
                f'💳 <a href="{html.escape(payment_link, quote=True)}">UPI payment link</a>'
            )
        base_caption = "\n".join(caption_lines)
        caption = f"{base_caption}\n👤 <b>Người nhận QR:</b> Chưa có người nhận"
        claim_token = _make_claim_token(claim_key)
        reply_markup = {
            "inline_keyboard": [[
                {"text": "🙋 Nhận QR", "callback_data": f"qrclaim:{claim_token}"}
            ]]
        }

        # ─── DISABLED: combo reply ─────────────────────────────────────────
        # Hiện tại không gửi tin reply chứa `email|password|secret` (spam channel
        # + đã có Output pane trên web UI để copy). Giữ code dạng comment để
        # bật lại sau bằng cách uncomment block này + block sendMessage bên dưới.
        # combo = f"{email}|{password}|{secret or ''}"
        # # Vừa spoiler vừa code: ẩn sau lớp spoiler, tap mở ra là code block
        # # với nút Copy (monospace). Telegram cho phép lồng <tg-spoiler> + <pre>.
        # reply_text = f"<tg-spoiler><pre>{html.escape(combo)}</pre></tg-spoiler>"
        # ──────────────────────────────────────────────────────────────────

        from curl_cffi import CurlMime
        from curl_cffi.requests import AsyncSession

        content = path.read_bytes()
        media_field = "document" if is_svg else "photo"
        method = "sendDocument" if is_svg else "sendPhoto"
        mime_type = "image/svg+xml" if is_svg else "image/png"

        # Build multipart: tất cả text fields PHẢI gắn vào CurlMime cùng file
        # vì curl_cffi không cho dùng đồng thời data= + multipart=.
        mp = CurlMime()
        mp.addpart(name="chat_id", data=str(self._chat_id).encode("utf-8"))
        mp.addpart(name="caption", data=caption.encode("utf-8"))
        mp.addpart(name="parse_mode", data=b"HTML")
        mp.addpart(name="reply_markup", data=json.dumps(reply_markup).encode("utf-8"))
        mp.addpart(
            name=media_field,
            content_type=mime_type,
            filename=path.name,
            data=content,
        )

        async with AsyncSession() as sess:
            try:
                media_payload = await self._call(sess, method, data={}, multipart=mp)
            finally:
                mp.close()
            message_id = (
                media_payload.get("result", {}).get("message_id")
                if isinstance(media_payload.get("result"), dict) else None
            )
            chat_id = (
                media_payload.get("result", {}).get("chat", {}).get("id")
                if isinstance(media_payload.get("result"), dict)
                and isinstance(media_payload.get("result", {}).get("chat"), dict)
                else None
            )
            if isinstance(message_id, int) and isinstance(chat_id, int):
                previous_state = self._qr_claims.get(claim_token)
                pending_result = (
                    previous_state.get("pending_result")
                    if isinstance(previous_state, dict)
                    else None
                )
                self._qr_claims[claim_token] = {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "base_caption": base_caption,
                    "claimed_by": None,
                    "claimed_by_user_id": None,
                    "claimed_by_username": None,
                    "claimed_at": None,
                    "result_status": None,
                    "result_notified_at": None,
                    "pending_result": pending_result,
                }
            # ─── DISABLED: combo reply (uncomment để bật lại) ──────────────
            # message_id = (
            #     media_payload.get("result", {}).get("message_id")
            #     if isinstance(media_payload.get("result"), dict) else None
            # )
            # reply_data: dict[str, Any] = {
            #     "chat_id": self._chat_id,
            #     "text": reply_text,
            #     "parse_mode": "HTML",
            # }
            # if message_id is not None:
            #     reply_data["reply_to_message_id"] = message_id
            # await self._call(sess, "sendMessage", data=reply_data)
            # ──────────────────────────────────────────────────────────────

        _log(_tg_line("sent", "✓", "QR + claim button (combo reply disabled)"))
        return True


# ── Singleton ───────────────────────────────────────────────────────────
_notifier: TelegramNotifier | None = None


def get_telegram_notifier() -> TelegramNotifier:
    global _notifier  # noqa: PLW0603
    if _notifier is None:
        _notifier = TelegramNotifier()
    return _notifier
