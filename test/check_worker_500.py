"""Check Worker logs API status for the OTP email from the current run."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GSH_DB_PATH", str(ROOT / "runtime" / "data.db"))

import httpx  # noqa: E402


EMAIL = "potency-wreaths-7z+lic81a@icloud.com"
DEFAULT_LOGS_URL = "https://icloud-cf-mail.n5pskgzs9g.workers.dev/logs"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _setting(key: str):
    from db import get_engine, get_settings_repo

    repo = get_settings_repo(get_engine())
    return repo.get(key)


def _resolve_worker_config() -> tuple[str, str]:
    logs_url = ""
    api_key = ""
    worker_config = _setting("mail_mode.worker_config")
    if isinstance(worker_config, dict):
        logs_url = str(worker_config.get("logs_url") or "")
        api_key = str(worker_config.get("api_key") or "")

    return (
        logs_url or os.environ.get("HYBRID_WORKER_LOGS_URL", "") or DEFAULT_LOGS_URL,
        api_key or os.environ.get("HYBRID_WORKER_API_KEY", ""),
    )


async def main() -> None:
    logs_url, api_key = _resolve_worker_config()
    headers = {"Accept": "application/json", "User-Agent": UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    url = f"{logs_url}?mail={quote(EMAIL.strip().lower())}"
    print(f"email={EMAIL}")
    print(f"logs_url={logs_url}")
    print(f"api_key_present={bool(api_key)}")
    async with httpx.AsyncClient(verify=True, timeout=20.0, follow_redirects=True) as client:
        response = await client.get(url, headers=headers)
    print(f"status={response.status_code}")
    print(f"content_type={response.headers.get('content-type', '')}")
    print(response.text[:800])


if __name__ == "__main__":
    asyncio.run(main())
