"""Check current Settings Store -> UPI manager proxy wiring.

Run:
    .venv/bin/python test/check_upi_proxy_runtime_wiring.py
"""
from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db import get_engine, get_settings_repo  # noqa: E402
from web.manager import UpiJob, UpiJobManager  # noqa: E402
from web.proxy_pool import get_proxy_pool  # noqa: E402


def main() -> int:
    engine = get_engine()
    repo = get_settings_repo(engine)
    settings = repo.list()

    manager = UpiJobManager(max_concurrent=1)
    manager.apply_settings(settings)

    pool = get_proxy_pool()
    status = pool.status()
    live = int(status.get("live") or 0)
    total = int(status.get("total") or 0)

    job = UpiJob(id="probe", email="probe@example.com", password="pw")
    first = pool.acquire()
    ordered = pool.ordered_for_job(first=first)
    if first:
        pool.release(first)

    proxy_from_step = manager.proxy_from_step
    via_steps = [step for step in range(1, 7) if ordered and step >= proxy_from_step]
    direct_steps = [step for step in range(1, 7) if step not in via_steps]

    print(f"proxy.pool total={total} live={live}", flush=True)
    print(f"ordered_for_job count={len(ordered)} first_present={bool(ordered)}", flush=True)
    print(f"upi.proxy_from_step={proxy_from_step}", flush=True)
    print(f"upi.login_proxy_url={'set' if manager.login_proxy_url else 'empty'}", flush=True)
    print(f"via_proxy_steps={via_steps or '-'} direct_steps={direct_steps or '-'}", flush=True)

    assert total > 0, "Settings Store proxy.pool đang rỗng"
    assert live > 0, "runtime ProxyPool live đang rỗng"
    assert ordered, "ordered_for_job không trả proxy nào"
    assert via_steps, "với config hiện tại không có step UPI nào dùng proxy"
    assert job.qr_number is None
    print("[PASS] current Settings -> UPI proxy wiring OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
