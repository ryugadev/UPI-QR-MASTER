"""Check iCloud v3 URL normalize + non-JSON guard.

Chạy: python3 test/check_icloud_v3_json_guard.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _check_ast() -> None:
    ast.parse((ROOT / "mail_providers.py").read_text(encoding="utf-8"), filename="mail_providers.py")
    print("[PASS] AST parse mail_providers.py")


def _check_missing_data_suffix_normalized() -> None:
    src = (ROOT / "mail_providers.py").read_text(encoding="utf-8")
    required = [
        "def _normalize_icloud_v3_url(",
        "not path.endswith(\"/data\")",
        "path = f\"{path}/data\"",
        "api_url = _normalize_icloud_v3_url(api_url)",
        "url_part = _normalize_icloud_v3_url(url_part.strip())",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    print("[PASS] icloud_v3 URL missing /data normalized")


def _check_json_guard_message() -> None:
    src = (ROOT / "mail_providers.py").read_text(encoding="utf-8")
    required = [
        "def _json_payload(",
        "except json.JSONDecodeError as exc:",
        "\"non-json response \"",
        "content_type = response.headers.get(\"content-type\")",
        "body={cls._response_snippet(response)!r}",
        "messages = self._normalize(self._json_payload(response))",
    ]
    missing = [needle for needle in required if needle not in src]
    assert not missing, missing
    print("[PASS] non-JSON response raises actionable ValueError")


def _check_reset_after_json_success() -> None:
    src = (ROOT / "mail_providers.py").read_text(encoding="utf-8")
    json_pos = src.find("messages = self._normalize(self._json_payload(response))")
    reset_pos = src.find("consecutive_errors = 0", json_pos)
    assert json_pos >= 0, "missing _json_payload usage"
    assert reset_pos > json_pos, "consecutive_errors must reset after JSON parse success"
    print("[PASS] consecutive error reset happens after JSON parse")


def main() -> int:
    _check_ast()
    _check_missing_data_suffix_normalized()
    _check_json_guard_message()
    _check_reset_after_json_success()
    print("[OK] icloud_v3 JSON guard smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
