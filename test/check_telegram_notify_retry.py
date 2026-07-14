from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANAGER = ROOT / "web" / "manager.py"


def main() -> int:
    src = MANAGER.read_text(encoding="utf-8")
    ast.parse(src, filename=str(MANAGER))
    checks = [
        ("retry budget", "max_attempts = 3" in src),
        ("transient classifier", "def _is_transient_tg_error" in src),
        ("timeout marker", '"curl: (28)"' in src),
        ("retry log", "[tg]   retry" in src),
        ("backoff sleep", "await asyncio.sleep(2.0 * attempt)" in src),
        ("final fail log", "[tg]   send            ✗" in src),
    ]
    failed = 0
    for label, ok in checks:
        if ok:
            print(f"[PASS] {label}", flush=True)
        else:
            failed += 1
            print(f"[FAIL] {label}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
