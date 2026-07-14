from __future__ import annotations

import re
import base64
import json
import sys
import urllib.error
import urllib.request
from html import unescape


def fetch(url: str) -> tuple[int, str, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, resp.geturl(), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, exc.geturl(), body


def compact(value: str, keep: int = 24) -> str:
    if len(value) <= keep * 2 + 3:
        return value
    return value[:keep] + "..." + value[-keep:]


def print_payload(text: str) -> None:
    match = re.search(r'<meta\s+id="payload"\s+data-message="([^"]+)"', text)
    if not match:
        print("payload=missing")
        return
    raw = match.group(1)
    padding = "=" * (-len(raw) % 4)
    try:
        decoded = base64.urlsafe_b64decode((raw + padding).encode("ascii"))
        payload = json.loads(decoded.decode("utf-8"))
    except Exception as exc:
        print(f"payload_decode_error={exc}")
        return
    print("payload_keys=" + ",".join(sorted(payload.keys())))
    for key in sorted(payload.keys()):
        value = payload[key]
        if isinstance(value, str):
            print(f"payload.{key}={compact(value, 120)}")
        elif isinstance(value, (int, float, bool)) or value is None:
            print(f"payload.{key}={value}")
        elif isinstance(value, dict):
            print(f"payload.{key}.keys={','.join(sorted(value.keys()))}")
            for child_key, child_value in sorted(value.items()):
                if isinstance(child_value, str):
                    print(f"payload.{key}.{child_key}={compact(child_value, 120)}")
                elif isinstance(child_value, (int, float, bool)) or child_value is None:
                    print(f"payload.{key}.{child_key}={child_value}")
        elif isinstance(value, list):
            print(f"payload.{key}.len={len(value)}")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_stripe_upi_link.py <stripe_upi_instructions_url>")
        return 2
    status, final_url, body = fetch(sys.argv[1])
    text = unescape(body)
    print_payload(text)
    upi_matches = sorted(set(re.findall(r"upi://[^\"'<>\\\s]+", text)))
    payment_intents = sorted(set(re.findall(r"pi_[A-Za-z0-9_]+", text)))
    setup_intents = sorted(set(re.findall(r"seti_[A-Za-z0-9_]+", text)))
    expired = bool(re.search(r"expired|no longer available|not available", text, re.I))
    print(f"status={status}")
    print(f"final_url={compact(final_url, 80)}")
    print(f"html_bytes={len(body.encode('utf-8'))}")
    print(f"expired_hint={expired}")
    print(f"upi_uri_count={len(upi_matches)}")
    for uri in upi_matches[:3]:
        print(f"upi_uri={compact(uri, 80)}")
    print(f"payment_intents={','.join(compact(v, 32) for v in payment_intents[:5])}")
    print(f"setup_intents={','.join(compact(v, 32) for v in setup_intents[:5])}")
    paths = sorted(set(re.findall(r"(?:src|href)=\"([^\"]+)\"", text)))
    for path in paths[:20]:
        print(f"asset={compact(path, 120)}")
    for key in ("stripe", "instructions", "qrcode", "qr", "upi", "client_secret", "publishable"):
        idx = text.lower().find(key)
        if idx >= 0:
            start = max(0, idx - 80)
            end = min(len(text), idx + 180)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            print(f"snippet[{key}]={compact(snippet, 160)}")
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    if title:
        print("title=" + re.sub(r"\s+", " ", title.group(1)).strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
