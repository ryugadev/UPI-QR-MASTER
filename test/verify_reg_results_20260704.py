"""Verify lại toàn bộ kết quả reg_results_20260704 với field đúng.

Bug đã fix: `run_full_reg_15acc.py` đọc sai key `two_factor_activated` (flat,
không tồn tại trong file JSON) → luôn hiển thị False. Field đúng là nested
`two_factor.activated`. Script này đọc lại toàn bộ .json đã sinh ra, in báo
cáo chuẩn với field đúng.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
RESULTS_DIR = ROOT / "test" / "reg_results_20260704"


def main() -> int:
    files = sorted(RESULTS_DIR.glob("acc*.json"))
    print("=" * 90, flush=True)
    print(f"Verify lại {len(files)} kết quả reg (field two_factor.activated đúng)", flush=True)
    print("=" * 90, flush=True)

    n_pass = 0
    n_fail = 0
    for f in files:
        idx = f.stem.replace("acc", "")
        tc = f"ACC-{idx}"
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[FAIL] {tc} — parse fail :: {exc}", flush=True)
            n_fail += 1
            continue

        success = data.get("success", False)
        email = data.get("email", "?")
        if not success:
            print(f"[FAIL] {tc} — {email} :: error={data.get('error', '')[:150]}", flush=True)
            n_fail += 1
            continue

        two_fa = bool((data.get("two_factor") or {}).get("activated"))
        password = data.get("password")
        otp_s = data.get("otp_seconds", -1)
        total_s = (data.get("phase1_seconds") or 0) + (data.get("phase2_seconds") or 0)
        print(
            f"[PASS] {tc} — {email} :: 2fa_activated={two_fa} "
            f"otp={otp_s:.1f}s total={total_s:.1f}s password={password!r}",
            flush=True,
        )
        n_pass += 1

    print("=" * 90, flush=True)
    print(f"Result: {n_pass} success / {n_fail} fail / {len(files)} total files", flush=True)
    print("=" * 90, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
