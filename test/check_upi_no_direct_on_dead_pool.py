from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANAGER = ROOT / "web" / "manager.py"


def main() -> int:
    src = MANAGER.read_text(encoding="utf-8")
    ast.parse(src, filename=str(MANAGER))
    checks = [
        ("dead reset log", "reset dead-set to avoid DIRECT UPI flow" in src),
        ("reset_dead call", "pool.reset_dead()" in src),
        ("guard pool has entries", "pool.size > 0" in src),
        ("reacquire after reset", "leased_proxy = pool.acquire()" in src),
        ("runtime status uses same pool", "_pool_status = pool.status()" in src),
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
