"""Static verify cho Retry Free UI + guard plan_check không bị downgrade thành PLAN ?.

Chạy: python3 test/check_upi_retry_free_button_and_plan_guard.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def must(name: str, cond: bool) -> None:
    if not cond:
        raise AssertionError(name)
    print(f"[PASS] {name}", flush=True)


def main() -> None:
    index_html = read("web/static/index.html")
    upi_js = read("web/static/upi.js")
    manager = read("web/manager.py")

    must("Retry Free button exists", 'id="upi-btn-retry-free"' in index_html)
    must("Retry Free DOM binding exists", "btnRetryFree:" in upi_js)
    must("Retry Free endpoint wired", "/api/upi/jobs/retry-expired-free" in upi_js)
    must("Retry Free confirms explicit action", "Retry các jobs QR đã hết hạn" in upi_js)

    must("check_plan snapshots previous plan early", "previous_plan_check = job.plan_check" in manager)
    must("check_plan preserves previous ok result on missing cookies", "missing cookies — giữ kết quả plan trước đó" in manager)
    must("check_plan preserves previous ok result on session fail", "session fail — giữ kết quả plan trước đó" in manager)
    must("Telegram notify logs skipped false result", "skipped (xem dòng [tg] trước đó)" in manager)


if __name__ == "__main__":
    main()
