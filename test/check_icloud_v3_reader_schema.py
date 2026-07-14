"""Verify iCloud v3 reader schema with top-level otp/message/inspected."""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mail_providers import IcloudV3Provider  # noqa: E402


PAYLOAD = {
    "ok": True,
    "email": "core_sateen20+pjwv3s@icloud.com",
    "found": True,
    "profile_email": "hochihi75@gmail.com",
    "requested_email": "core_sateen20+pjwv3s@icloud.com",
    "normalized_email": "core_sateen20@icloud.com",
    "matched_alias": True,
    "otp": "171904",
    "message": {
        "id": "19f2604f30c6116b",
        "date": "Fri, 03 Jul 2026 03:27:59 +0000",
        "requested_email": "core_sateen20+pjwv3s@icloud.com",
        "normalized_email": "core_sateen20@icloud.com",
        "matched_alias": True,
        "otp": "171904",
        "subject_redacted": "Your temporary ChatGPT verification code",
    },
    "inspected": [
        {
            "id": "19f2604f30c6116b",
            "date": "Fri, 03 Jul 2026 03:27:59 +0000",
            "requested_email": "core_sateen20+pjwv3s@icloud.com",
            "normalized_email": "core_sateen20@icloud.com",
            "matched_alias": True,
            "otp": "171904",
            "subject_redacted": "Your temporary ChatGPT verification code",
        }
    ],
}


class FakeResponse:
    status_code = 200

    def json(self):
        return PAYLOAD


class FakeClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url):
        return FakeResponse()


class FakeProvider(IcloudV3Provider):
    def _build_client(self):
        return FakeClient()


async def main_async() -> str:
    provider = FakeProvider(
        email="core_sateen20+pjwv3s@icloud.com",
        api_url="https://example.com/readmail/token/data?view_token=12345678%40",
    )
    return await provider.poll_otp(
        recipient="core_sateen20+pjwv3s@icloud.com",
        started_at=datetime.now(timezone.utc),
        timeout_seconds=1.0,
        poll_interval_seconds=1.0,
        log=lambda message: None,
    )


def main() -> int:
    messages = IcloudV3Provider._normalize(PAYLOAD)
    if len(messages) != 1:
        print(f"FAIL normalize len={len(messages)}")
        return 1
    code = asyncio.run(main_async())
    if code != "171904":
        print(f"FAIL poll_otp code={code!r}")
        return 1
    print("PASS reader schema otp=171904")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
