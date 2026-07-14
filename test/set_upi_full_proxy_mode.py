"""Set current UPI proxy policy to full proxy mode (step 1-6).

Run:
    .venv/bin/python test/set_upi_full_proxy_mode.py
"""
from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db import get_engine, get_settings_repo  # noqa: E402


def main() -> int:
    repo = get_settings_repo(get_engine())
    repo.set("upi.proxy_from_step", 1)
    print("upi.proxy_from_step set to 1 (full proxy mode: steps 1-6)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
