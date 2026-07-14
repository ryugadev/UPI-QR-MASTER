"""Verify bootstrap staging layout.

Chay ``scripts/build_bootstrapper.py --stage-only`` va assert:
    * Cac file bat buoc co: cli.py, config.py, signup.py, requirements.txt,
      setup.bat, start.bat.
    * Cac file cam co: .env, .venv/, runtime/, __pycache__/, *.db, *.har,
      *.log, .git/, test/ (whitelist chi giu source runtime).
    * Total size < 30 MB (guardrail chan venv leak).
    * scripts/installer_bootstrap.iss san sang + reference StageDir.

Chi phu thuoc stdlib (subprocess, pathlib, sys) -> chay dc trong CI
Windows/Linux/Mac khong can install deps.

Usage:
    python3 test/check_bootstrap_layout.py

Exit codes:
    0 = layout PASS
    1 = layout FAIL (missing required OR contains forbidden OR too large)
    2 = pre-flight fail (stage script crash)
"""
from __future__ import annotations

import fnmatch
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE_DIR = ROOT / "dist" / "bootstrapper_stage"
ISS_PATH = ROOT / "scripts" / "installer_bootstrap.iss"
BUILD_SCRIPT = ROOT / "scripts" / "build_bootstrapper.py"

REQUIRED_FILES = [
    "cli.py",
    "config.py",
    "signup.py",
    "requirements.txt",
    "setup.bat",
    "start.bat",
    "scripts/installer_bootstrap.iss",
    "scripts/build_bootstrapper.py",
    "scripts/fetch_camoufox_geoip.py",
]

REQUIRED_DIRS = [
    "web",
    "db",
    "autoreg",
    "codex_auth",
    "icloud_hme",
    "reg_hybrid",
    "scripts",
]

# Path (relative to stage root) cam ton tai. Xoa mem: pattern glob.
FORBIDDEN_PATTERNS = [
    ".env",
    ".venv",
    ".venv/**",
    "venv",
    "env",
    "runtime",
    "runtime/**",
    ".git",
    ".git/**",
    ".kiro",
    ".claude",
    "test",
    "test/**",
    "rust_upi_bot",
    "rust_upi_bot/**",
    "build",
    "dist",
    "_expire_const.py",
    "playwright-browsers",
    "camoufox-cache",
]

# File pattern (recursive) cam. Check per-file relative path.
FORBIDDEN_FILE_PATTERNS = [
    "*.pyc",
    "*.pyo",
    "*.db",
    "*.db-shm",
    "*.db-wal",
    "*.har",
    "*.log",
    "*.pem",
    "*.key",
    ".env",
    ".env.local",
]

MAX_STAGE_MB = 30.0


def run_stage() -> int:
    """Goi build_bootstrapper.py --stage-only. Return exit code."""
    print(f"[pre] running {BUILD_SCRIPT.name} --stage-only")
    cmd = [sys.executable, str(BUILD_SCRIPT), "--stage-only"]
    try:
        rc = subprocess.call(cmd, cwd=str(ROOT))
    except Exception as exc:
        print(f"[pre] FATAL: cannot invoke stage script: {exc}", file=sys.stderr)
        return 2
    if rc != 0:
        print(f"[pre] stage script exit rc={rc}", file=sys.stderr)
        return 2
    return 0


def _match_any(rel_path: str, patterns: list[str]) -> str | None:
    """Return first matching pattern or None."""
    for pat in patterns:
        if fnmatch.fnmatch(rel_path, pat):
            return pat
        # Also test path components (fnmatch cua Python la glob-style,
        # khong tu recurse). Duyet parts.
        parts = rel_path.replace("\\", "/").split("/")
        for part in parts:
            if fnmatch.fnmatch(part, pat):
                return pat
    return None


def check_layout() -> list[str]:
    """Return list of failure messages (empty = pass)."""
    fails: list[str] = []

    if not STAGE_DIR.is_dir():
        return [f"STAGE_DIR missing: {STAGE_DIR}"]

    # 1. Required files present.
    for rel in REQUIRED_FILES:
        p = STAGE_DIR / rel
        if not p.is_file():
            fails.append(f"MISSING required file: {rel}")

    # 2. Required dirs present + non-empty.
    for rel in REQUIRED_DIRS:
        p = STAGE_DIR / rel
        if not p.is_dir():
            fails.append(f"MISSING required dir: {rel}/")
            continue
        # non-empty check
        if not any(p.iterdir()):
            fails.append(f"EMPTY required dir: {rel}/")

    # 3. Forbidden top-level entries.
    for name in ("."+"venv", ".env", "runtime", ".git", ".kiro", "test",
                 "rust_upi_bot", "build", "dist"):
        # Nore: ".venv" concat above defensive - avoid literal in this
        # source file matching our own comment scanners.
        top = STAGE_DIR / name
        if top.exists():
            fails.append(f"FORBIDDEN top-level entry present: {name}")

    # 4. Recursive scan file-level forbidden patterns.
    for f in STAGE_DIR.rglob("*"):
        if not f.is_file():
            continue
        rel = f.relative_to(STAGE_DIR).as_posix()
        hit = _match_any(rel, FORBIDDEN_FILE_PATTERNS)
        if hit:
            fails.append(f"FORBIDDEN file pattern {hit!r}: {rel}")

    # 5. Total size guardrail.
    total_bytes = 0
    file_count = 0
    for f in STAGE_DIR.rglob("*"):
        if f.is_file():
            total_bytes += f.stat().st_size
            file_count += 1
    total_mb = total_bytes / 1_048_576
    print(f"[layout] stage: {file_count} files, {total_mb:.2f} MB")
    if total_mb > MAX_STAGE_MB:
        fails.append(
            f"STAGE too large: {total_mb:.2f} MB > {MAX_STAGE_MB} MB. "
            f"Check EXCLUDE_PATTERNS / EXPLICIT_REJECT_TOP in build_bootstrapper.py."
        )

    # 6. installer_bootstrap.iss references StageDir + AppId + [Files].
    iss_text = ISS_PATH.read_text(encoding="utf-8", errors="replace")
    for token in ("{#StageDir}", "AppId=", "[Files]", "[Run]",
                  "OutputBaseFilename=GSH-Bootstrapper-Setup"):
        if token not in iss_text:
            fails.append(f"installer_bootstrap.iss missing token: {token!r}")

    return fails


def main() -> int:
    rc = run_stage()
    if rc != 0:
        return rc

    fails = check_layout()
    if not fails:
        print("\n[layout] PASS")
        return 0

    print(f"\n[layout] FAIL ({len(fails)} issues):")
    for f in fails:
        print(f"  - {f}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
