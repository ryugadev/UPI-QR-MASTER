"""Verify setup.bat (Windows) parity voi setup.sh.

Kiem tra:
  [1] AST parse scripts/fetch_camoufox_geoip.py — no syntax error.
  [2] setup.bat --help -> exit 0 + in "Usage:".
  [3] setup.bat --bogus -> exit != 0 + in "unknown arg".
  [4] setup.bat --port  -> exit != 0 + in "thieu value" (missing arg).
  [5] Static content check: dung requirements.txt, dung PY 3.13, dung
      mklink /J, co label parse cac co --port/--host/--db/--runtime/
      --hide-reg/--no-auth/--unsafe-expose-network.

Chi chay tren Windows (bat file). Bo qua tren OS khac.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAIL = 0


def check(cond: bool, msg: str) -> None:
    global FAIL
    tag = "PASS" if cond else "FAIL"
    print(f"[{tag}] {msg}")
    if not cond:
        FAIL = 1


def run_bat(args: list[str]) -> tuple[int, str]:
    """Chay setup.bat qua cmd, tra (returncode, combined stdout+stderr)."""
    cmd = ["cmd", "/c", str(ROOT / "setup.bat"), *args]
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    helper = ROOT / "scripts" / "fetch_camoufox_geoip.py"
    bat = ROOT / "setup.bat"

    # [1] AST parse helper.
    try:
        ast.parse(helper.read_text(encoding="utf-8"))
        check(True, f"[1] AST parse {helper.name} OK")
    except SyntaxError as e:
        check(False, f"[1] AST parse {helper.name} FAIL: {e}")

    # [5] Static content check.
    src = bat.read_text(encoding="utf-8", errors="replace")
    check("requirements.txt" in src, "[5a] setup.bat: dung requirements.txt")
    check("py -3.13" in src, "[5b] setup.bat: probe Python 3.13 qua py launcher")
    check("mklink /J" in src, "[5c] setup.bat: dung mklink /J cho junction shim")
    check("scripts\\fetch_camoufox_geoip.py" in src,
          "[5d] setup.bat: goi helper fetch_camoufox_geoip.py")
    check(":auto_install_python" in src,
          "[5g] setup.bat: co label :auto_install_python (fallback cai Python)")
    check("winget install" in src and "Python.Python.3.13" in src,
          "[5h] setup.bat: thu winget install Python.Python.3.13 truoc")
    check("python.org/ftp/python" in src,
          "[5i] setup.bat: fallback direct download python.org")
    check("InstallAllUsers=0" in src,
          "[5j] setup.bat: silent install user-scope (khong can admin)")
    for flag in (
        "--port", "--host", "--db", "--runtime",
        "--hide-reg", "--no-auth", "--unsafe-expose-network",
    ):
        check(
            f'"{flag}"' in src or f"=={flag}" in src or f'"%ARG%"=="{flag}"' in src,
            f"[5e] setup.bat: parse co {flag}",
        )
    check("shim_link" in src.lower() or "SHIM_LINK" in src,
          "[5f] setup.bat: co SHIM_LINK variable")

    # Chi chay bat file tren Windows.
    if os.name != "nt":
        print("[SKIP] runtime bat tests (khong phai Windows)")
        return FAIL

    # [2] --help
    rc, out = run_bat(["--help"])
    check(rc == 0 and "Usage:" in out, f"[2] --help -> rc=0 + Usage :: rc={rc}")

    # [3] unknown arg
    rc, out = run_bat(["--bogus"])
    check(rc != 0 and "unknown arg" in out,
          f"[3] --bogus -> rc!=0 + 'unknown arg' :: rc={rc}")

    # [4] missing value cho --port
    rc, out = run_bat(["--port"])
    check(rc != 0 and "thieu value" in out,
          f"[4] --port (no val) -> rc!=0 + 'thieu value' :: rc={rc}")

    return FAIL


if __name__ == "__main__":
    rc = main()
    print()
    print("[SUMMARY] all PASS" if rc == 0 else "[SUMMARY] FAIL")
    sys.exit(rc)
