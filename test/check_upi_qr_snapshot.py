from __future__ import annotations

import json
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "runtime" / "data.db"
API_URL = "http://127.0.0.1:8083/api/upi/jobs"
INDEX_URL = "http://127.0.0.1:8083/"


def read_web_token() -> str:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "select value from settings where key = ?",
            ("web.auth_token",),
        ).fetchone()
    if not row or not isinstance(row[0], str) or not row[0].strip():
        raise RuntimeError("web.auth_token not found in Settings Store")
    return row[0].strip()


def fetch_jobs(token: str) -> dict:
    req = urllib.request.Request(API_URL, headers={"X-API-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"api HTTP {exc.code}: {body}") from exc


def read_embedded_token() -> str:
    with urllib.request.urlopen(INDEX_URL, timeout=8) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    match = re.search(r'<meta\s+name="auth-token"\s+content="([^"]*)"', html)
    if not match or not match.group(1).strip():
        raise RuntimeError("embedded auth-token meta not found")
    return match.group(1).strip()


def main() -> int:
    show_all = len(sys.argv) > 1 and sys.argv[1].lower() == "all"
    qr_number = 3 if show_all else (int(sys.argv[1]) if len(sys.argv) > 1 else 3)
    token = read_web_token()
    try:
        data = fetch_jobs(token)
    except RuntimeError as exc:
        if "HTTP 401" not in str(exc):
            raise
        data = fetch_jobs(read_embedded_token())
    jobs = data.get("jobs") or []
    if show_all:
        rows = []
        for job in jobs:
            rows.append({
                "id": job.get("id"),
                "email": job.get("email"),
                "status": job.get("status"),
                "qr_number": job.get("qr_number"),
                "qr_path": job.get("qr_path"),
                "qr_expires_at": job.get("qr_expires_at"),
                "error": job.get("error"),
            })
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    matched = [j for j in jobs if j.get("qr_number") == qr_number]
    if not matched:
        numbers = [j.get("qr_number") for j in jobs if j.get("qr_number")]
        print(f"NOT_FOUND qr_number={qr_number} existing={numbers}")
        return 2
    for job in matched:
        out = {
            "id": job.get("id"),
            "email": job.get("email"),
            "status": job.get("status"),
            "qr_number": job.get("qr_number"),
            "qr_path": job.get("qr_path"),
            "qr_expires_at": job.get("qr_expires_at"),
            "payment_link": job.get("payment_link"),
            "error": job.get("error"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
