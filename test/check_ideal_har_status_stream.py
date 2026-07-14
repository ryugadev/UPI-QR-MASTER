"""Kiểm tra nội dung SSE stream `/status` (eventsource) trong HAR record iDEAL,
và tìm request nào (nếu có) trả về ảnh QR / mã QR trực tiếp.

Chạy: python3 test/check_ideal_har_status_stream.py
"""
from __future__ import annotations

import json
from pathlib import Path

HAR_PATH = Path(
    "/Volumes/SSD/Developments/TOOL/gpt_signup_hybrid/runtime/research_logs/"
    "web_record_20260704-000744_manual/trace.har"
)


def main() -> None:
    print(f"[1/2] Loading HAR: {HAR_PATH}", flush=True)
    data = json.loads(HAR_PATH.read_text(encoding="utf-8"))
    entries = data.get("log", {}).get("entries", [])
    print(f"[2/2] Total entries: {len(entries)}", flush=True)

    for e in entries:
        req = e.get("request", {})
        url = req.get("url", "")
        if "/status" not in url and "eventsource" not in json.dumps(e.get("_resourceType", "")):
            continue
        if "tx.ideal.nl" in url or "pay.ideal.nl" in url:
            resp = e.get("response", {})
            content = resp.get("content", {})
            print("URL:", url, flush=True)
            print("Status:", resp.get("status"), flush=True)
            print("MimeType:", content.get("mimeType"), flush=True)
            print("Size:", content.get("size"), flush=True)
            print("Text:", (content.get("text") or "")[:2000], flush=True)
            print("---", flush=True)

    # Tìm mọi response có content-type image/* trên domain ideal
    print("\n[SEARCH] image responses on ideal domains (excluding /static/):", flush=True)
    for e in entries:
        url = e.get("request", {}).get("url", "")
        if "ideal" not in url or "/static/" in url:
            continue
        content = e.get("response", {}).get("content", {})
        mime = content.get("mimeType", "")
        if mime.startswith("image/"):
            print(url, "->", mime, "size=", content.get("size"), flush=True)


if __name__ == "__main__":
    main()
