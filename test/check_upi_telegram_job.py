from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "runtime" / "data.db"
BASE_URL = "http://127.0.0.1:8083"


def _read_web_token() -> str:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            ("web.auth_token",),
        ).fetchone()
    if not row or not isinstance(row[0], str) or not row[0].strip():
        raise RuntimeError("web.auth_token not found")
    value = json.loads(row[0])
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("web.auth_token invalid")
    return value.strip()


def _mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        return local[0] + "***@" + domain if local else "***@" + domain
    return local[:2] + "***@" + domain


def _api_json(path: str, token: str, *, method: str = "GET") -> dict:
    req = urllib.request.Request(BASE_URL + path, method=method)
    req.add_header("X-API-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc


def _find_job(jobs: list[dict], qr_number: int) -> dict | None:
    for job in jobs:
        if job.get("qr_number") == qr_number:
            return job
    return None


def _looks_missing_telegram(lines: list[str]) -> bool:
    tg = _tg_lines(lines)
    has_sent = any("[tg]" in line and "sent" in line and "✓" in line for line in tg)
    has_failed_send = any("[tg]" in line and "send" in line and "✗" in line for line in tg)
    has_skip_no_qr_sent = any("QR chưa gửi Telegram" in line for line in tg)
    return not has_sent and (has_failed_send or has_skip_no_qr_sent)


def _tg_lines(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        if "[tg]" in line or "telegram" in line.lower():
            out.append(line)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("qr_number", type=int, nargs="?")
    parser.add_argument("--resend", action="store_true")
    parser.add_argument("--all-tg", action="store_true")
    parser.add_argument("--scan-missed", action="store_true")
    args = parser.parse_args()

    token = _read_web_token()
    jobs_data = _api_json("/api/upi/jobs", token)
    jobs = jobs_data.get("jobs") or []
    if args.scan_missed:
        missed: list[dict] = []
        for candidate in jobs:
            job_id = candidate.get("id")
            if not job_id:
                continue
            detail = _api_json(f"/api/upi/jobs/{job_id}", token)
            if not detail.get("qr_path"):
                continue
            log_data = _api_json(f"/api/upi/jobs/{job_id}/log", token)
            lines = log_data.get("log") or []
            if _looks_missing_telegram(lines):
                missed.append({
                    "id": job_id,
                    "qr_number": detail.get("qr_number"),
                    "email": _mask_email(detail.get("email")),
                    "status": detail.get("status"),
                    "last_tg": _tg_lines(lines)[-3:],
                })
        print(json.dumps({"missed": missed}, ensure_ascii=False, indent=2))
        return 0

    if args.qr_number is None:
        raise SystemExit("qr_number is required unless --scan-missed is used")
    job = _find_job(jobs, args.qr_number)
    if not job:
        numbers = [j.get("qr_number") for j in jobs if j.get("qr_number")]
        print(json.dumps({
            "found": False,
            "qr_number": args.qr_number,
            "existing_qr_numbers": numbers,
        }, ensure_ascii=False, indent=2))
        return 2

    job_id = job.get("id")
    detail = _api_json(f"/api/upi/jobs/{job_id}", token) if job_id else job
    log_data = _api_json(f"/api/upi/jobs/{job_id}/log", token) if job_id else {"log": []}
    lines = log_data.get("log") or []
    tg = _tg_lines(lines)
    summary = {
        "found": True,
        "id": job_id,
        "email": _mask_email(detail.get("email")),
        "status": detail.get("status"),
        "qr_number": detail.get("qr_number"),
        "qr_path": detail.get("qr_path"),
        "qr_file_exists": bool(detail.get("qr_path") and Path(detail["qr_path"]).exists()),
        "error": detail.get("error"),
        "tg_lines": tg if args.all_tg else tg[-12:],
    }
    if args.resend:
        try:
            result = _api_json(f"/api/upi/jobs/{job_id}/notify", token, method="POST")
            summary["resend"] = result
        except Exception as exc:  # noqa: BLE001
            summary["resend_error"] = f"{type(exc).__name__}: {exc}"
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
