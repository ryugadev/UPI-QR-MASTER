#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from web.auth import get_token  # noqa: E402


BASE_URL = "http://127.0.0.1:8083"


def _get_json(path: str) -> dict:
    req = Request(
        BASE_URL + path,
        headers={"X-API-Token": get_token()},
        method="GET",
    )
    with urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    try:
        data = _get_json("/api/upi/jobs")
    except HTTPError as exc:
        print(f"[FAIL] API HTTP {exc.code}: {exc.reason}", flush=True)
        return 1
    except URLError as exc:
        print(f"[FAIL] API connect failed: {exc}", flush=True)
        return 1

    jobs = data.get("jobs") or []
    matches = [job for job in jobs if job.get("qr_number") == 17]
    if not matches:
        print(f"[FAIL] không thấy job qr_number=17 trong {len(jobs)} jobs hiện tại", flush=True)
        return 1
    job = matches[-1]
    job_id = job.get("id")
    detail = _get_json(f"/api/upi/jobs/{job_id}") if job_id else job
    out = {
        "id": detail.get("id"),
        "email": detail.get("email"),
        "status": detail.get("status"),
        "qr_number": detail.get("qr_number"),
        "qr_path": detail.get("qr_path"),
        "qr_expires_at": detail.get("qr_expires_at"),
        "amount": detail.get("amount"),
        "plan_check": detail.get("plan_check"),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
