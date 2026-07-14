from __future__ import annotations

import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
DB_CANDIDATES = [
    ROOT / "runtime" / "data.db",
    ROOT / "gpt_tool" / "runtime" / "data.db",
]
BASE_URL = "http://127.0.0.1:8083"


def _decode(value: str | None):
    if value is None:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return "<corrupt-json>"


def _mask_proxy(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return "<empty>"
    if "://" in text:
        parsed = urlsplit(text)
        host = parsed.hostname or "?"
        port = f":{parsed.port}" if parsed.port else ""
        user = "***@" if parsed.username else ""
        return f"{parsed.scheme}://{user}{host}{port}"
    parts = text.split(":")
    if len(parts) >= 2:
        host, port = parts[0], parts[1]
        suffix = ":***" if len(parts) > 2 else ""
        return f"{host}:{port}{suffix}"
    return "<invalid>"


def _read_settings(db_path: Path) -> dict:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT key, value, updated_at FROM settings ORDER BY key"
        ).fetchall()
    finally:
        conn.close()
    return {
        row["key"]: {
            "value": _decode(row["value"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    }


def _show_pool(label: str, settings: dict, key: str, mode_key: str) -> None:
    item = settings.get(key, {})
    proxies = item.get("value") or []
    mode = (settings.get(mode_key, {}) or {}).get("value") or "round_robin"
    print(f"{label}: count={len(proxies)} mode={mode}")
    for idx, proxy in enumerate(proxies[:5], start=1):
        print(f"  {idx}. {_mask_proxy(proxy)}")
    if len(proxies) > 5:
        print(f"  ... +{len(proxies) - 5} more")


def _show_value(settings: dict, key: str, default) -> None:
    item = settings.get(key)
    if item is None:
        print(f"{key}: <missing> default={default!r}")
        return
    value = item.get("value")
    if key.endswith("proxy_url") and value:
        value = _mask_proxy(value)
    print(f"{key}: {value!r} updated_at={item.get('updated_at')}")


def _http_json(path: str, token: str | None = None) -> dict:
    req = urllib.request.Request(BASE_URL + path)
    if token:
        req.add_header("X-API-Token", token)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(path: str, payload: dict, token: str | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + path,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    if token:
        req.add_header("X-API-Token", token)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_embedded_token(html: str) -> str | None:
    marker = '<meta name="auth-token" content="'
    start = html.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = html.find('"', start)
    if end < 0:
        return None
    token = html[start:end].strip()
    return token or None


def _read_loopback_token() -> str | None:
    try:
        with urllib.request.urlopen(BASE_URL + "/", timeout=5) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except (OSError, urllib.error.URLError):
        return None
    return _extract_embedded_token(html)


def _read_db_token() -> str | None:
    for db_path in DB_CANDIDATES:
        if not db_path.exists():
            continue
        try:
            settings = _read_settings(db_path)
        except sqlite3.Error:
            continue
        token = (settings.get("web.auth_token") or {}).get("value")
        if isinstance(token, str) and token.strip():
            return token.strip()
    return None


def _show_runtime() -> None:
    token = _read_loopback_token() or _read_db_token()
    print(f"== runtime API {BASE_URL} ==")
    if not token:
        print("runtime: unavailable or no loopback token embedded")
        return
    try:
        proxy_cfg = _http_json("/api/proxy/pool", token)
        upi_cfg = _http_json("/api/upi/config", token)
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        print(f"runtime: API unavailable: {type(exc).__name__}: {exc}")
        return
    runtime = proxy_cfg.get("runtime") or {}
    dead = runtime.get("dead") or []
    print(
        "default runtime pool: "
        f"stored={len(proxy_cfg.get('proxies') or [])} "
        f"total={runtime.get('total')} live={runtime.get('live')} "
        f"dead={len(dead)} mode={runtime.get('mode')!r}"
    )
    print(
        "UPI runtime config: "
        f"proxy_from_step={upi_cfg.get('proxy_from_step')} "
        f"login_proxy_url={'set' if upi_cfg.get('login_proxy_url') else 'empty'} "
        f"max_concurrent={upi_cfg.get('max_concurrent')}"
    )


def _reset_dead_runtime() -> int:
    token = _read_loopback_token() or _read_db_token()
    if not token:
        print("reset: cannot find auth token")
        return 1
    try:
        proxy_cfg = _http_json("/api/proxy/pool", token)
        saved = _post_json(
            "/api/proxy/pool",
            {
                "proxies": proxy_cfg.get("proxies") or [],
                "rotation_mode": proxy_cfg.get("rotation_mode") or "round_robin",
            },
            token,
        )
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        print(f"reset: failed: {type(exc).__name__}: {exc}")
        return 1
    runtime = saved.get("runtime") or {}
    print(
        "reset: ok "
        f"total={runtime.get('total')} live={runtime.get('live')} "
        f"dead={len(runtime.get('dead') or [])}"
    )
    return 0


def _sync_upi_runtime_from_db() -> int:
    token = _read_loopback_token() or _read_db_token()
    if not token:
        print("sync-upi: cannot find auth token")
        return 1
    settings: dict | None = None
    for db_path in DB_CANDIDATES:
        if not db_path.exists():
            continue
        loaded = _read_settings(db_path)
        if "upi.proxy_from_step" in loaded or "upi.login_proxy_url" in loaded:
            settings = loaded
            break
    if settings is None:
        print("sync-upi: no UPI settings found")
        return 1
    payload: dict = {}
    proxy_from_step = (settings.get("upi.proxy_from_step") or {}).get("value")
    login_proxy_url = (settings.get("upi.login_proxy_url") or {}).get("value")
    if isinstance(proxy_from_step, int):
        payload["proxy_from_step"] = proxy_from_step
    if isinstance(login_proxy_url, str):
        payload["login_proxy_url"] = login_proxy_url
    if not payload:
        print("sync-upi: no supported fields found")
        return 1
    try:
        result = _post_json("/api/upi/config", payload, token)
    except (OSError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        print(f"sync-upi: failed: {type(exc).__name__}: {exc}")
        return 1
    print(
        "sync-upi: ok "
        f"proxy_from_step={result.get('proxy_from_step')} "
        f"login_proxy_url={'set' if result.get('login_proxy_url') else 'empty'}"
    )
    return 0


def main() -> int:
    if "--reset-dead" in sys.argv:
        return _reset_dead_runtime()
    if "--sync-upi" in sys.argv:
        return _sync_upi_runtime_from_db()
    found = False
    for db_path in DB_CANDIDATES:
        if not db_path.exists():
            continue
        found = True
        print(f"== {db_path.relative_to(ROOT)} ==")
        settings = _read_settings(db_path)
        _show_pool("default proxy.pool (Session/Link/UPI)", settings, "proxy.pool", "proxy.rotation_mode")
        _show_pool("reg-only proxy.reg_pool", settings, "proxy.reg_pool", "proxy.reg_rotation_mode")
        _show_value(settings, "upi.proxy_from_step", 3)
        _show_value(settings, "upi.login_proxy_url", "")
        print()
    _show_runtime()
    if not found:
        print("No DB files found")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
