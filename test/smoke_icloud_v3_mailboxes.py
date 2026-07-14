"""Smoke test 15 iCloud v3 mailboxes — nhanh, không dùng browser.

Cho mỗi mailbox: gọi trực tiếp URL Worker v2, verify:
- HTTP 200
- JSON body parse được
- Đếm số message tồn tại + codes hiện có (không quan trọng, chỉ log)

Output báo cáo format:
  [PASS/FAIL] MB-XX — <email> :: <detail>

Không tốn quota send OTP, không cần browser. Mục tiêu: filter mailbox chết
trước khi chạy full reg end-to-end.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# Import trực tiếp module để bypass package __init__.
import importlib.util as _util
_spec = _util.spec_from_file_location("mail_providers", ROOT / "mail_providers.py")
_mp = _util.module_from_spec(_spec)
sys.modules["mail_providers"] = _mp
_spec.loader.exec_module(_mp)


COMBOS_FILE = ROOT / "test" / "icloud_v3_combos_20260704.txt"


def _log(tag: str, tc_id: str, msg: str, detail: str = "") -> None:
    line = f"[{tag}] {tc_id} — {msg}"
    if detail:
        line += f" :: {detail}"
    print(line, flush=True)


async def _check_mailbox(idx: int, email: str, url: str) -> tuple[bool, str]:
    """Return (ok, detail)."""
    tc = f"MB-{idx:02d}"
    provider = _mp.IcloudV3Provider(email=email, api_url=url)
    try:
        async with provider._build_client() as client:
            t0 = time.monotonic()
            resp = await client.get(url)
            elapsed = time.monotonic() - t0
            if resp.status_code != 200:
                return False, f"HTTP {resp.status_code} ({elapsed:.1f}s)"
            try:
                data = resp.json()
            except Exception as exc:
                return False, f"JSON parse fail: {exc}"
            messages = provider._normalize(data)
            n_msg = len(messages)
            # Đếm codes hiện có (từ mail chưa xử lý)
            codes = []
            for m in messages[:5]:  # 5 mail đầu
                subj = str(m.get("subject") or "")
                body = (
                    m.get("htmlBody")
                    or m.get("bodyText")
                    or m.get("text")
                    or m.get("body")
                    or ""
                )
                code = _mp._extract_otp(subj, str(body))
                if code:
                    codes.append(code)
            return True, (
                f"HTTP 200 ({elapsed:.1f}s) msgs={n_msg} "
                f"codes={codes[:3] if codes else '[]'}"
            )
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


async def main() -> int:
    lines = [
        ln.strip() for ln in COMBOS_FILE.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    print("=" * 78, flush=True)
    print(f"iCloud v3 mailbox smoke test — {len(lines)} mailboxes", flush=True)
    print("=" * 78, flush=True)

    results = []
    for i, line in enumerate(lines, start=1):
        try:
            email, url = _mp.IcloudV3Provider.parse_line(line)
        except _mp.IcloudV3ParseError as exc:
            _log("FAIL", f"MB-{i:02d}", f"parse fail: {line[:60]}", str(exc))
            results.append((f"MB-{i:02d}", False, "", str(exc)))
            continue

        ok, detail = await _check_mailbox(i, email, url)
        tag = "PASS" if ok else "FAIL"
        _log(tag, f"MB-{i:02d}", email, detail)
        results.append((f"MB-{i:02d}", ok, email, detail))

    print("=" * 78, flush=True)
    passed = sum(1 for _, ok, _, _ in results if ok)
    print(f"Result: {passed}/{len(results)} mailboxes OK", flush=True)
    print("=" * 78, flush=True)
    # Log format cho user
    print("\n=== Mailbox alive list (để copy vào Reg tab) ===", flush=True)
    for tc, ok, email, _ in results:
        if ok:
            # In cả email và url gốc
            idx = int(tc.split("-")[1]) - 1
            print(lines[idx], flush=True)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
