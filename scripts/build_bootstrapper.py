"""Build orchestrator cho GSH Windows *bootstrapper* installer.

**Kh\u00e1c v\u1edbi ``build_exe.py``**: KH\u00d4NG d\u00f9ng PyInstaller, KH\u00d4NG bundle
Python runtime / Chromium / Camoufox. Ch\u1ec9 stage source code Python + batch
scripts v\u00e0o m\u1ed9t th\u01b0 m\u1ee5c s\u1ea1ch, r\u1ed3i g\u1ecdi Inno Setup ISCC.exe compile
th\u00e0nh 1 file ``GSH-Bootstrapper-Setup.exe`` **r\u1ea5t nh\u1eb9** (~5\u201310 MB).

Khi user ch\u1ea1y installer:
    1. Wizard extract source v\u00e0o ``%LOCALAPPDATA%\\GSH`` (per-user, no UAC).
    2. Post-install ``setup.bat`` auto ch\u1ea1y \u2192 fetch Python 3.13 (winget /
       python.org), pip install deps, playwright firefox, camoufox binary.
    3. Sau \u0111\u00f3 start web UI + default browser t\u1ef1 m\u1edf tab v\u1edbi token URL.

Usage:
    python scripts/build_bootstrapper.py
    python scripts/build_bootstrapper.py --iscc "C:/Program Files (x86)/Inno Setup 6/ISCC.exe"
    python scripts/build_bootstrapper.py --stage-only    # ch\u1ec9 stage, KH\u00d4NG compile

Env:
    ISCC        Path t\u1edbi ISCC.exe (default: t\u00ecm trong PATH ho\u1eb7c standard install).

Output:
    dist/bootstrapper_stage/     Staged source (t\u1ea1m th\u1eddi).
    dist/GSH-Bootstrapper-Setup.exe   Installer cu\u1ed1i c\u00f9ng.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Force UTF-8 stdout tr\u00ean Windows \u2014 default cp1252 kh\u00f4ng encode d\u01b0\u1ee3c
# unicode chars trong log.
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STAGE_DIR = PROJECT_ROOT / "dist" / "bootstrapper_stage"

# ----------------------------------------------------------------------------
# Stage manifest
# ----------------------------------------------------------------------------
#
# Whitelist (top-level entries kept in the installer). Ch\u1ecdn whitelist thay
# v\u00ec blacklist \u2014 an to\u00e0n h\u01a1n: file l\u1ea1 (secrets, artifact) kh\u00f4ng b\u1ecb l\u1ecdt.
# N\u1ebfu th\u00eam module Python m\u1edbi \u1edf root \u2192 nh\u1edb th\u00eam v\u00e0o \u0111\u00e2y.
#
# T\u1ea5t c\u1ea3 .py files \u1edf root cu\u0303ng \u0111\u01b0\u1ee3c include m\u1eb7c \u0111\u1ecbnh (xem
# ``_iter_root_files``). Danh s\u00e1ch d\u01b0\u1edbi ch\u1ec9 li\u1ec7t k\u00ea *folders* v\u00e0 non-Python
# files c\u1ea7n giu\u0304.

INCLUDE_TOP_DIRS = {
    # Python packages
    "autoreg",
    "codex_auth",
    "db",
    "icloud_hme",
    "reg_hybrid",
    "tasks",
    "web",
    "scripts",       # installer.iss, exe_entry.py, fetch_camoufox_geoip.py \u2026
    # Static / non-Python assets
    "docs",          # user documentation
}

INCLUDE_TOP_FILES = {
    # Batch launchers
    "setup.bat",
    "start.bat",
    "setup.sh",
    # Metadata
    "requirements.txt",
    "requirements-build.txt",
    ".env.example",
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    "CHANGELOG.md",
    "README.md",
    "README.en.md",
    "README.vi.md",
    "README.hi.md",
    "README.id.md",
    "README.zh.md",
    "skills-lock.json",
    # In-page sentinel JS (l\u01b0u root, cli.py import path relative)
    "openai_sentinel_in_page.js",
    "openai_sentinel_quickjs.js",
}

# Pattern loai file trong m\u1ecdi ch\u1ecd (recursive) khi copy.
EXCLUDE_PATTERNS = [
    "__pycache__",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.so",
    "*.dylib",
    "*.log",
    "*.har",
    "*.db",
    "*.db-shm",
    "*.db-wal",
    "*.zip",
    "*.pem",
    "*.key",
    ".DS_Store",
    "Thumbs.db",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    ".coverage",
    "htmlcov",
    ".gitnexus",
    ".playwright-mcp",
    ".omx",
    "target",  # rust_upi_bot/target (n\u1ebfu ai include)
    "node_modules",
]

# Top-level entries **explicitly** rejected (di\u1ec5n gi\u1ea3i lu\u1eadt whitelist n\u01a1i
# c\u1ea7n b\u1ecf sung, khi c\u00f3 xung \u0111\u1ed9t).
EXPLICIT_REJECT_TOP = {
    ".venv", "venv", "env",
    ".git", ".github",      # git history + CI workflows kh\u00f4ng c\u1ea7n runtime
    ".kiro", ".claude", ".idea", ".vscode",
    "runtime", "data",
    "build", "dist",
    "test",                 # test folder n\u1eb7ng, kh\u00f4ng c\u1ea7n runtime
    "rust_upi_bot",         # Rust project separate; kh\u00f4ng import t\u1eeb Python
    ".agents",
    ".env",                 # secrets \u2014 KH\u00d4NG bao gi\u1edd bundle
    ".env.docker.example",
    ".env.local",
    ".dockerignore",
    ".repomixignore",
    ".gitignore",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.tunnel.yml",
    "docker-entrypoint.sh",
    "playwright-browsers",
    "camoufox-cache",
    "_expire_const.py",     # PyInstaller-only generated file
}


def _should_exclude(name: str) -> bool:
    """M\u1ed9t path component match EXCLUDE_PATTERNS?"""
    return any(fnmatch.fnmatch(name, pat) for pat in EXCLUDE_PATTERNS)


def _copy_tree(src: Path, dst: Path) -> tuple[int, int]:
    """Copy ``src`` \u2192 ``dst`` (recursive), skip EXCLUDE_PATTERNS.

    Returns:
        (file_count, total_bytes)
    """
    files = 0
    total_bytes = 0
    dst.mkdir(parents=True, exist_ok=True)

    for entry in src.iterdir():
        if _should_exclude(entry.name):
            continue

        target = dst / entry.name
        if entry.is_dir():
            sub_f, sub_b = _copy_tree(entry, target)
            files += sub_f
            total_bytes += sub_b
        elif entry.is_file():
            shutil.copy2(entry, target)
            files += 1
            total_bytes += entry.stat().st_size
        # Symlinks / special files: skip.

    return files, total_bytes


def _iter_root_python_files(root: Path) -> list[Path]:
    """L\u1ea5y t\u1ea5t c\u1ea3 .py file \u1edf root (kh\u00f4ng recurse). B\u1ecf ``_expire_const.py``."""
    out: list[Path] = []
    for entry in root.iterdir():
        if not entry.is_file():
            continue
        if entry.suffix != ".py":
            continue
        if entry.name in EXPLICIT_REJECT_TOP:
            continue
        out.append(entry)
    return sorted(out)


def stage_source(stage_dir: Path) -> tuple[int, int]:
    """Stage source code v\u00e0o ``stage_dir``. Idempotent (x\u00f3a + t\u1ea1o l\u1ea1i).

    Returns:
        (file_count, total_bytes)
    """
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    total_files = 0
    total_bytes = 0

    # 1. Copy whitelisted top-level dirs.
    for name in sorted(INCLUDE_TOP_DIRS):
        src = PROJECT_ROOT / name
        if not src.is_dir():
            print(f"[stage] skip missing dir: {name}", flush=True)
            continue
        dst = stage_dir / name
        f, b = _copy_tree(src, dst)
        total_files += f
        total_bytes += b
        print(f"[stage] copied {name}/ ({f} files, {b / 1024:.1f} KB)", flush=True)

    # 2. Copy whitelisted top-level files.
    for name in sorted(INCLUDE_TOP_FILES):
        src = PROJECT_ROOT / name
        if not src.is_file():
            print(f"[stage] skip missing file: {name}", flush=True)
            continue
        dst = stage_dir / name
        shutil.copy2(src, dst)
        total_files += 1
        total_bytes += src.stat().st_size

    # 3. Copy ALL .py files \u1edf root (cli.py, config.py, signup.py, models.py, \u2026).
    for src in _iter_root_python_files(PROJECT_ROOT):
        dst = stage_dir / src.name
        shutil.copy2(src, dst)
        total_files += 1
        total_bytes += src.stat().st_size

    # 4. Sanity checks \u2014 essential runtime files phai co.
    required = ["cli.py", "config.py", "signup.py", "requirements.txt",
                "setup.bat", "start.bat"]
    missing = [r for r in required if not (stage_dir / r).exists()]
    if missing:
        raise RuntimeError(
            f"[stage] essential files missing after stage: {missing}. "
            f"Check whitelist in build_bootstrapper.py."
        )

    return total_files, total_bytes


def find_iscc(cli_hint: str | None = None) -> Path | None:
    """T\u00ecm ISCC.exe path.

    Priority:
        1. ``--iscc`` CLI arg
        2. env ``ISCC``
        3. PATH lookup (``shutil.which``)
        4. Standard install paths
    """
    if cli_hint:
        p = Path(cli_hint)
        return p if p.is_file() else None

    env_val = os.environ.get("ISCC")
    if env_val:
        p = Path(env_val)
        if p.is_file():
            return p

    which = shutil.which("ISCC.exe") or shutil.which("iscc")
    if which:
        return Path(which)

    # Standard Windows install paths (Inno Setup 6).
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files (x86)\Inno Setup 5\ISCC.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c

    return None


def compile_installer(iscc: Path, iss: Path, stage_dir: Path,
                      output_dir: Path) -> int:
    """G\u1ecdi ISCC.exe compile ``iss`` v\u1edbi define ``StageDir=<abs path>``.

    Returns:
        ISCC exit code.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    # ISCC define syntax: /DName=Value. Value chua space -> phai quote thu cong
    # tr\u00ean cmd line, subprocess list-form s\u1ebd t\u1ef1 quote khi c\u1ea7n.
    cmd = [
        str(iscc),
        f"/DStageDir={stage_dir}",
        f"/O{output_dir}",
        "/Q",
        str(iss),
    ]
    print(f"[iscc] {' '.join(str(c) for c in cmd)}", flush=True)
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument(
        "--iscc",
        default=None,
        help="Path t\u1edbi ISCC.exe. Default: t\u00ecm t\u1ef1 \u0111\u1ed9ng (PATH, env ISCC, "
             "standard install).",
    )
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="Ch\u1ec9 stage source, KH\u00d4NG compile installer (debug).",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "dist"),
        help="Th\u01b0 m\u1ee5c \u0111\u00edch cho GSH-Bootstrapper-Setup.exe (default: dist/).",
    )
    args = parser.parse_args()

    print(f"[build] PROJECT_ROOT = {PROJECT_ROOT}", flush=True)
    print(f"[build] STAGE_DIR    = {STAGE_DIR}", flush=True)

    files, total_bytes = stage_source(STAGE_DIR)
    print(
        f"[stage] DONE \u2014 {files} files, {total_bytes / 1_048_576:.2f} MB",
        flush=True,
    )

    if args.stage_only:
        print("[build] --stage-only \u2192 skip ISCC compile.", flush=True)
        return 0

    iss = PROJECT_ROOT / "scripts" / "installer_bootstrap.iss"
    if not iss.is_file():
        print(f"[build] ERROR: installer script not found: {iss}",
              file=sys.stderr)
        return 1

    iscc = find_iscc(args.iscc)
    if iscc is None:
        print(
            "[build] ERROR: ISCC.exe not found.\n"
            "  Install Inno Setup 6: https://jrsoftware.org/isdl.php\n"
            "  Or pass path: python scripts/build_bootstrapper.py "
            "--iscc \"C:/Program Files (x86)/Inno Setup 6/ISCC.exe\"",
            file=sys.stderr,
        )
        return 1
    print(f"[build] ISCC \u2192 {iscc}", flush=True)

    output_dir = Path(args.output_dir).resolve()
    rc = compile_installer(iscc, iss, STAGE_DIR, output_dir)
    if rc != 0:
        print(f"[build] ISCC compile FAILED rc={rc}", file=sys.stderr)
        return rc

    out_exe = output_dir / "GSH-Bootstrapper-Setup.exe"
    if not out_exe.is_file():
        print(f"[build] ERROR: expected output missing: {out_exe}",
              file=sys.stderr)
        return 1

    size_mb = out_exe.stat().st_size / 1_048_576
    print(f"[build] OK -> {out_exe} ({size_mb:.2f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
