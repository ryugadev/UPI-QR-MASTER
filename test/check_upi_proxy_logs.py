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
    if not row or not isinstance(row[0], str):
        raise RuntimeError("web.auth_token not found")
    value = json.loads(row[0])
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("web.auth_token invalid")
    return value.strip()


def _api_json(path: str, token: str) -> dict:
    req = urllib.request.Request(BASE_URL + path)
    req.add_header("X-API-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc


def _mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


def _interesting_proxy_line(line: str) -> bool:
    low = line.lower()
    return (
        "[proxy]" in line
        or "proxy policy" in low
        or "proxy=direct" in low
        or "proxy=via" in low
        or "proxy_from_step" in low
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--qr", type=int, default=None)
    args = parser.parse_args()

    token = _read_web_token()
    jobs_data = _api_json("/api/upi/jobs", token)
    jobs = jobs_data.get("jobs") or []
    rows: list[dict] = []
    selected = jobs
    if args.qr is not None:
        selected = [job for job in jobs if job.get("qr_number") == args.qr]
    for job in selected[-max(1, args.limit):]:
        job_id = job.get("id")
        if not job_id:
            continue
        detail = _api_json(f"/api/upi/jobs/{job_id}", token)
        log_data = _api_json(f"/api/upi/jobs/{job_id}/log", token)
        lines = [
            line for line in (log_data.get("log") or [])
            if _interesting_proxy_line(line)
        ]
        rows.append({
            "id": job_id,
            "email": _mask_email(detail.get("email")),
            "status": detail.get("status"),
            "qr_number": detail.get("qr_number"),
            "error": detail.get("error"),
            "proxy_lines": lines[-20:],
        })
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
