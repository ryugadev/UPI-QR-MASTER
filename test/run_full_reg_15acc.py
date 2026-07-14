"""Chạy full Reg end-to-end tuần tự cho 15 acc iCloud v3 (2026-07-04).

Mỗi acc: gọi `python3 cli.py signup --icloud-v3 ...` bằng subprocess, capture
stdout/stderr, parse SignupResult JSON cuối, ghi báo cáo per-account theo
format [PASS/FAIL] ACC-XX — <email> :: <detail>.

Không chạy song song (yêu cầu user: "chạy mỗi lần 1 acc thôi").
Không dùng proxy (yêu cầu user: "chạy luôn ko cần proxy").

Chạy: python3 test/run_full_reg_15acc.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
COMBOS_FILE = ROOT / "test" / "icloud_v3_combos_20260704.txt"
RESULTS_DIR = ROOT / "test" / "reg_results_20260704"
RESULTS_DIR.mkdir(exist_ok=True)

# Tên + ngày sinh random nhẹ cho mỗi acc (đa dạng để tránh pattern giống nhau
# 100% — không phải né anti-ban nghiêm túc, chỉ tránh trùng y hệt acc trước).
_NAMES = [
    ("Emma Carter", "1998-04-12"),
    ("Liam Johnson", "1995-08-23"),
    ("Olivia Brown", "2000-01-30"),
    ("Noah Davis", "1997-11-05"),
    ("Ava Wilson", "1999-06-18"),
    ("Ethan Miller", "1996-03-27"),
    ("Sophia Moore", "2001-09-14"),
    ("Mason Taylor", "1994-12-02"),
    ("Isabella Anderson", "1998-07-08"),
    ("Lucas Thomas", "2000-05-21"),
    ("Mia Jackson", "1997-02-16"),
    ("James White", "1999-10-30"),
    ("Amelia Harris", "1996-08-09"),
    ("Benjamin Martin", "2001-01-25"),
    ("Charlotte Thompson", "1995-04-19"),
]


def _log(tag: str, tc_id: str, msg: str, detail: str = "") -> None:
    line = f"[{tag}] {tc_id} — {msg}"
    if detail:
        line += f" :: {detail}"
    print(line, flush=True)


def run_one(idx: int, email: str, url: str, name: str, birthdate: str) -> tuple[bool, str]:
    """Chạy 1 acc. Return (ok, detail)."""
    tc = f"ACC-{idx:02d}"
    combo_line = f"{email}|{url}"
    output_path = RESULTS_DIR / f"acc{idx:02d}.json"

    cmd = [
        str(ROOT / ".venv" / "bin" / "python"), "cli.py", "signup",
        "--icloud-v3", combo_line,
        "--name", name,
        "--birthdate", birthdate,
        "--headless",
        "--output", str(output_path),
    ]

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT),
            capture_output=True, text=True,
            timeout=360,  # 300s OTP budget + margin phase2/mfa
        )
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - t0
        return False, f"TIMEOUT sau {elapsed:.0f}s (360s cap)"

    elapsed = time.monotonic() - t0
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""

    # Lưu full log ra file để debug sau (không in hết ra console — quá dài)
    log_path = RESULTS_DIR / f"acc{idx:02d}.log"
    log_path.write_text(
        f"=== STDOUT ===\n{stdout}\n=== STDERR ===\n{stderr}\n", encoding="utf-8"
    )

    if proc.returncode != 0:
        # Lấy vài dòng cuối stdout/stderr cho detail
        tail = (stdout.strip().splitlines()[-3:] if stdout.strip() else []) + \
               (stderr.strip().splitlines()[-3:] if stderr.strip() else [])
        return False, (
            f"exit_code={proc.returncode} elapsed={elapsed:.1f}s "
            f"tail={' | '.join(tail)[:300]}"
        )

    # Parse output JSON
    if not output_path.exists():
        return False, f"output JSON không tồn tại (exit 0 nhưng thiếu file) elapsed={elapsed:.1f}s"

    try:
        result = json.loads(output_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"JSON parse fail: {exc}"

    success = result.get("success", False)
    if not success:
        return False, f"success=False error={result.get('error')!r} elapsed={elapsed:.1f}s"

    otp_s = result.get("otp_seconds", -1)
    # LƯU Ý: file JSON lưu theo SignupResult.model_dump() → field là
    # `two_factor.activated` (nested), KHÔNG phải `two_factor_activated`
    # (flat) — cái flat đó chỉ tồn tại ở summary in stdout (cli.py), không
    # được ghi vào file. Đọc đúng field nested.
    two_fa = bool((result.get("two_factor") or {}).get("activated"))
    total_s = result.get("phase1_seconds", 0) + result.get("phase2_seconds", 0)
    return True, (
        f"OK elapsed={elapsed:.1f}s otp={otp_s:.1f}s total={total_s:.1f}s "
        f"2fa_activated={two_fa} password={result.get('password')!r}"
    )


def main() -> int:
    lines = [
        ln.strip() for ln in COMBOS_FILE.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    # ACC-01 (glows.spurn.48+lppa1dc) đã reg thành công trước đó qua pilot
    # test riêng (test/run_acc01_result.json) — bỏ qua để tránh double-register
    # (server trả invalid_auth_step "email đã đăng ký").
    skip_indices = {1}
    print("=" * 90, flush=True)
    print(
        f"Full Reg end-to-end — {len(lines)} acc (skip {sorted(skip_indices)} đã "
        f"reg từ pilot), sequential, no proxy",
        flush=True,
    )
    print("=" * 90, flush=True)

    results: list[tuple[str, bool, str, str]] = []
    for i, line in enumerate(lines, start=1):
        if i in skip_indices:
            email_preview = line.split("|", 1)[0]
            _log("SKIP", f"ACC-{i:02d}", email_preview, "đã reg từ pilot test trước đó")
            results.append((f"ACC-{i:02d}", True, email_preview, "SKIP (đã reg từ pilot)"))
            continue
        parts = line.split("|", 1)
        if len(parts) != 2:
            _log("FAIL", f"ACC-{i:02d}", "parse combo fail", line[:60])
            results.append((f"ACC-{i:02d}", False, "", "parse fail"))
            continue
        email, url = parts[0].strip(), parts[1].strip()
        name, birthdate = _NAMES[(i - 1) % len(_NAMES)]

        print(f"\n--- [{i}/{len(lines)}] Bắt đầu {email} ---", flush=True)
        ok, detail = run_one(i, email, url, name, birthdate)
        tag = "PASS" if ok else "FAIL"
        _log(tag, f"ACC-{i:02d}", email, detail)
        results.append((f"ACC-{i:02d}", ok, email, detail))

    print("\n" + "=" * 90, flush=True)
    passed = sum(1 for _, ok, _, _ in results if ok)
    print(f"TỔNG KẾT: {passed}/{len(results)} acc SUCCESS", flush=True)
    print("=" * 90, flush=True)
    for tc, ok, email, detail in results:
        tag = "PASS" if ok else "FAIL"
        print(f"[{tag}] {tc} — {email} :: {detail}", flush=True)

    # Ghi báo cáo tổng ra file
    report_path = RESULTS_DIR / "SUMMARY.txt"
    with report_path.open("w", encoding="utf-8") as f:
        f.write(f"TỔNG KẾT: {passed}/{len(results)} acc SUCCESS\n\n")
        for tc, ok, email, detail in results:
            tag = "PASS" if ok else "FAIL"
            f.write(f"[{tag}] {tc} — {email} :: {detail}\n")
    print(f"\nBáo cáo đầy đủ: {report_path}", flush=True)

    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
