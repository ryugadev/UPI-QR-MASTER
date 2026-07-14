#!/usr/bin/env python3
"""Smoke FastAPI lifespan và các route custom sau merge, không mở socket."""

from __future__ import annotations

import os
import sys
import asyncio
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DB_PATH = ROOT / "test" / "_smoke_merged_web.db"
os.environ["GSH_DB_PATH"] = str(DB_PATH)


def main() -> None:
    from db import get_engine, get_settings_repo
    from web.server import app, on_shutdown, on_startup

    try:

        async def _smoke() -> None:
            import httpx

            from web.auth import get_token

            await asyncio.wait_for(on_startup(), timeout=10.0)
            paths = {route.path for route in app.routes}
            required = {
                "/api/nick-plus",
                "/api/nick-plus/import-upi",
                "/api/nick-plus/take",
                "/api/cdk/config",
                "/api/cdk/jobs",
                "/api/cdk/jobs/{job_id}",
                "/api/upi/jobs/{job_id}/notify",
                "/api/upi/jobs/retry-expired-free",
            }
            assert required <= paths, sorted(required - paths)

            settings = get_settings_repo(get_engine())
            settings.set("upi.run_until_plus", True)
            assert settings.get("upi.run_until_plus") is True

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                token_header = {"X-API-Token": get_token()}
                denied = await client.post(
                    "/api/reg/proxy/pool",
                    json={"proxies": [], "rotation_mode": "round_robin"},
                )
                assert denied.status_code == 401, denied.text
                allowed = await client.post(
                    "/api/reg/proxy/pool",
                    headers=token_header,
                    json={"proxies": [], "rotation_mode": "round_robin"},
                )
                assert allowed.status_code == 200, allowed.text

                cdk_denied = await client.get("/api/cdk/config")
                assert cdk_denied.status_code == 401, cdk_denied.text
                cdk_config = await client.post(
                    "/api/cdk/config",
                    headers=token_header,
                    json={"job_timeout": 180},
                )
                assert cdk_config.status_code == 200, cdk_config.text
                assert cdk_config.json() == {
                    "max_concurrent": 1,
                    "job_timeout": 180.0,
                }
                assert settings.get("cdk.job_timeout") == 180

                # Missing accessToken creates a terminal validation job without
                # launching Playwright or making an external request.
                cdk_add = await client.post(
                    "/api/cdk/jobs",
                    headers=token_header,
                    json={
                        "cdks": ["UPI-LINK-SMOKE"],
                        "sessions": [{"email": "invalid@example.com"}],
                    },
                )
                assert cdk_add.status_code == 200, cdk_add.text
                cdk_payload = cdk_add.json()
                assert cdk_payload["added"] == 1
                assert cdk_payload["jobs"][0]["status"] == "error"
                cdk_job_id = cdk_payload["jobs"][0]["id"]

                cdk_job = await client.get(
                    f"/api/cdk/jobs/{cdk_job_id}", headers=token_header
                )
                assert cdk_job.status_code == 200, cdk_job.text
                cdk_log = await client.get(
                    f"/api/cdk/jobs/{cdk_job_id}/log", headers=token_header
                )
                assert cdk_log.status_code == 200, cdk_log.text
                cdk_delete = await client.delete(
                    f"/api/cdk/jobs/{cdk_job_id}", headers=token_header
                )
                assert cdk_delete.status_code == 200, cdk_delete.text
                cdk_missing = await client.get(
                    f"/api/cdk/jobs/{cdk_job_id}", headers=token_header
                )
                assert cdk_missing.status_code == 404, cdk_missing.text
            await asyncio.wait_for(on_shutdown(), timeout=10.0)

        asyncio.run(_smoke())
    finally:
        for suffix in ("", "-shm", "-wal"):
            path = Path(f"{DB_PATH}{suffix}")
            if path.exists():
                path.unlink()

    print("merged web smoke OK")


if __name__ == "__main__":
    main()
