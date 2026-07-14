"""Đọc trace.har để lấy body response của request `initiate` (rid 706) và
request `status` (SSE) trong record iDEAL, phục vụ viết requirements.

Chạy: python3 test/check_ideal_har_initiate_response.py
"""
from __future__ import annotations

import json
from pathlib import Path

HAR_PATH = Path(
    "/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/runtime/research_logs/"
    "web_record_20260704-000744_manual/trace.har"
)


def main() -> None:
    print(f"[1/3] Loading HAR: {HAR_PATH}", flush=True)
    data = json.loads(HAR_PATH.read_text(encoding="utf-8"))
    entries = data.get("log", {}).get("entries", [])
    print(f"[2/3] Total entries: {len(entries)}", flush=True)

    targets = ("/initiate", "/status", "supportedIssuers", "qrCode", "deeplink")
    found = 0
    for e in entries:
        url = e.get("request", {}).get("url", "")
        if "pay.ideal.nl/api" not in url and "tx.ideal.nl" not in url:
            continue
        content = e.get("response", {}).get("content", {})
        text = content.get("text")
        if text is None:
            continue
        found += 1
        print(f"\n[3/3] --- MATCH #{found} ---", flush=True)
        print("URL:", url, flush=True)
        print("Status:", e.get("response", {}).get("status"), flush=True)
        print("MimeType:", content.get("mimeType"), flush=True)
        print("BodySize:", content.get("size"), flush=True)
        snippet = text[:4000]
        print("Body (first 4000 chars):", flush=True)
        print(snippet, flush=True)

    print(f"\n[DONE] matched entries with body: {found}", flush=True)


if __name__ == "__main__":
    main()
