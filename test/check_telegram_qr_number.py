from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


manager = read("web/manager.py")
notifier = read("web/telegram_notifier.py")
server = read("web/server.py")
upi_js = read("web/static/upi.js")

ast.parse(manager, filename="web/manager.py")
ast.parse(notifier, filename="web/telegram_notifier.py")
ast.parse(server, filename="web/server.py")

assert "qr_number: int | None = None" in manager
assert '"qr_number": self.qr_number' in manager
assert "self._qr_counter: int = 0" in manager
assert "def _assign_qr_number" in manager
assert "def _reset_qr_counter" in manager
assert "self._reset_qr_counter()\n        await self._reset_plus_counter()" in manager
assert "qr_number=job.qr_number" in manager
assert "QR #{int(qr_number)}" in notifier
assert "Plus counter và QR Number đã reset" in notifier
assert "qr_number=job.qr_number" in server
assert "Number.isInteger(j.qr_number)" in upi_js

print("OK: Telegram/UI dùng cùng QR Number và Stop All reset counter")
