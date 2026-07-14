"""Regression: QR number must stay stable after counter reset/stop.

Run:
    .venv/bin/python test/check_upi_qr_counter_stability.py
"""
from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from web.manager import UpiJob, UpiJobManager  # noqa: E402


def main() -> int:
    manager = UpiJobManager(max_concurrent=1)

    old = UpiJob(id="old", email="old@example.com", password="pw")
    old.status = "success"
    old.qr_path = "/tmp/old.png"
    manager.jobs[old.id] = old
    manager.order.append(old.id)

    first_number = manager._assign_qr_number(old)
    assert first_number == 1, first_number

    manager._reset_qr_counter()
    assert old.qr_number == first_number, "reset counter không được xoá số QR cũ"

    new = UpiJob(id="new", email="new@example.com", password="pw")
    new.status = "success"
    new.qr_path = "/tmp/new.png"
    manager.jobs[new.id] = new
    manager.order.append(new.id)

    second_number = manager._assign_qr_number(new)
    assert second_number == first_number + 1, (
        "QR mới không được duplicate số QR cũ còn đang hiển thị"
    )

    print("[PASS] QR counter reset keeps existing numbers stable", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
