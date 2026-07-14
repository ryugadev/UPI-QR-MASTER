"""Scan toàn bộ .py trong repo, extract 3rd-party top-level imports, so với
``requirements-build.txt`` để tìm dep thiếu (nguyên nhân ModuleNotFoundError
sau khi PyInstaller build).

Chạy: python3 test/check_missing_build_deps.py
Exit 0 nếu không thiếu, 1 nếu có.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Stdlib modules đã shipped với Python 3.13. Không cần lock vào file — Python
# runtime lo. Danh sách tối thiểu để filter noise; miss vài stdlib không sao
# (sẽ hiện trong "missing" nhưng ta grep bỏ khi thấy stdlib rõ).
_STDLIB = {
    "__future__", "abc", "argparse", "array", "asyncio", "atexit", "base64",
    "bisect", "builtins", "bz2", "cmath", "codecs", "collections", "colorsys",
    "concurrent", "configparser", "contextlib", "contextvars", "copy", "csv",
    "ctypes", "dataclasses", "datetime", "decimal", "difflib", "dis",
    "email", "enum", "errno", "faulthandler", "fnmatch", "fractions",
    "functools", "gc", "getopt", "getpass", "gettext", "glob", "gzip",
    "hashlib", "heapq", "hmac", "html", "http", "importlib", "inspect", "io",
    "ipaddress", "itertools", "json", "keyword", "linecache", "locale",
    "logging", "lzma", "mailbox", "math", "mimetypes", "multiprocessing",
    "netrc", "numbers", "operator", "os", "pathlib", "pickle", "platform",
    "plistlib", "posixpath", "pprint", "pty", "queue", "random", "re",
    "readline", "reprlib", "resource", "runpy", "sched", "secrets", "select",
    "selectors", "shlex", "shutil", "signal", "site", "smtplib", "socket",
    "socketserver", "sqlite3", "ssl", "stat", "string", "struct", "subprocess",
    "sys", "sysconfig", "tarfile", "tempfile", "termios", "textwrap",
    "threading", "time", "timeit", "token", "tokenize", "traceback",
    "tracemalloc", "tty", "types", "typing", "unicodedata", "unittest",
    "urllib", "uuid", "warnings", "wave", "weakref", "webbrowser", "winreg",
    "winsound", "wsgiref", "xml", "xmlrpc", "zipapp", "zipfile", "zipimport",
    "zlib", "zoneinfo",
    # Windows-only / Unix-only stdlib — import điều kiện, không cần pip.
    "msvcrt", "_thread", "_socket", "_typeshed", "fcntl", "grp", "pwd",
    "resource", "syslog", "termios", "tty", "pty",
}

# Local top-level packages/modules trong repo — không phải 3rd-party.
_LOCAL_TOP_LEVEL: set[str] = set()

# Map import-name → pip-name (khác nhau). Cover các case chuẩn.
_IMPORT_TO_PIP = {
    "yaml": "PyYAML",
    "PIL": "qrcode[pil]",  # qua qrcode[pil] extra
    "cv2": "opencv-python",
    "dotenv": "python-dotenv",
    "socks": "PySocks",
    "Crypto": "pycryptodome",
    "faker": "faker",
    "curl_cffi": "curl_cffi",
    "playwright_stealth": "playwright-stealth",
    "camoufox": "camoufox",
    "browserforge": "browserforge",
    "apify_fingerprint_datapoints": "apify_fingerprint_datapoints",
    "typing_extensions": "typing_extensions",
    "annotated_types": "annotated-types",
    "pydantic_core": "pydantic_core",
}


# Local generated files (không tồn tại lúc scan static, nhưng có runtime).
_GENERATED_LOCAL = {
    "_expire_const",  # sinh bởi scripts/build_exe.py trước khi PyInstaller
}

# Known-missing 3rd-party imports (không có trên PyPI hoặc dep runtime-optional).
# Import chỉ trigger khi user chọn code path tương ứng → NOT block exe boot.
# Add here nếu bạn chấp nhận feature X không hoạt động trong exe. Nếu muốn
# feature X hoạt động → tìm gói tương đương / clone repo / bundle thủ công.
_KNOWN_MISSING = {
    # reg_hybrid.relay imports `chatgpt_camoufox` (không có trên PyPI, không
    # có mirror local). Reg mode "hybrid" sẽ crash lazy import; Reg mode
    # "browser" + các flow khác không ảnh hưởng.
    "chatgpt_camoufox",
}


def _discover_local_modules() -> set[str]:
    """Tất cả folder/.py ở root repo được coi là local (không cần cài pip).

    GIỮ file bắt đầu bằng ``_`` (vd ``_expire_check.py``, ``_browser_retry.py``)
    vì chúng là local module thật sự — chỉ skip dotfile (`.env`, `.git`) và
    thư mục artifact như build/dist/test.
    """
    skip_dirs = {"test", "tests", "dist", "build", "docs", "scripts",
                 "__pycache__", ".git", ".venv", "venv", "node_modules",
                 ".agents", ".kiro", ".playwright-mcp", ".vscode",
                 ".github", "playwright-browsers", "runtime",
                 # Spec-only project (chưa vào exe bundle) — bỏ qua để
                 # false positive không noise.
                 "ideal_qr_tool"}
    local: set[str] = set()
    for entry in ROOT.iterdir():
        name = entry.name
        if name.startswith(".") or name in skip_dirs:
            continue
        if entry.is_dir() and (entry / "__init__.py").exists():
            local.add(name)
        elif entry.is_file() and name.endswith(".py"):
            local.add(name[:-3])
    local |= _GENERATED_LOCAL
    return local


def _is_type_checking_block(node: ast.AST) -> bool:
    """Detect ``if TYPE_CHECKING:`` — import trong đó chỉ để type hint,
    KHÔNG chạy runtime → không cần pip dep."""
    if not isinstance(node, ast.If):
        return False
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return True
    return False


def _extract_imports(py_file: Path) -> set[str]:
    """Trả top-level import names (chỉ phần đầu, vd 'foo.bar' → 'foo').

    Skip ``if TYPE_CHECKING:`` block — imports trong đó không runtime.
    """
    try:
        source = py_file.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return set()
    try:
        tree = ast.parse(source, filename=str(py_file))
    except SyntaxError:
        return set()

    imports: set[str] = set()

    def _visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if _is_type_checking_block(child):
                continue  # bỏ qua toàn bộ subtree — type hint only
            if isinstance(child, ast.Import):
                for alias in child.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(child, ast.ImportFrom):
                if child.level > 0:
                    continue  # relative
                if child.module:
                    imports.add(child.module.split(".")[0])
            else:
                _visit(child)

    _visit(tree)
    return imports


def _parse_requirements(req_file: Path) -> set[str]:
    """Parse requirements.txt → set tên package (lower, chuẩn hoá)."""
    if not req_file.is_file():
        return set()
    pkgs: set[str] = set()
    for raw in req_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        # Bỏ extras + version specifier
        m = re.match(r"^([A-Za-z0-9_.\-]+)", line)
        if m:
            pkgs.add(m.group(1).lower().replace("_", "-"))
    return pkgs


def _norm(name: str) -> str:
    return name.lower().replace("_", "-")


def main() -> int:
    global _LOCAL_TOP_LEVEL
    _LOCAL_TOP_LEVEL = _discover_local_modules()
    print(f"[1/4] local top-level modules ({len(_LOCAL_TOP_LEVEL)}):",
          ", ".join(sorted(_LOCAL_TOP_LEVEL)), flush=True)

    # Scan repo (bỏ folder không đi vào exe). ``ideal_qr_tool`` là spec
    # WIP chưa nằm trong ``gsh.spec`` SOURCE_DIRS → import trong đó không
    # ảnh hưởng exe hiện tại.
    exclude_dirs = {".git", ".venv", "venv", "node_modules", "dist", "build",
                    "__pycache__", ".playwright-mcp", ".agents", ".kiro",
                    "test", "tests", "docs", "ideal_qr_tool"}
    py_files: list[Path] = []
    for path in ROOT.rglob("*.py"):
        parts = set(path.relative_to(ROOT).parts)
        if parts & exclude_dirs:
            continue
        py_files.append(path)
    print(f"[2/4] scan {len(py_files)} .py files", flush=True)

    all_imports: set[str] = set()
    for f in py_files:
        all_imports |= _extract_imports(f)

    # Filter chỉ giữ 3rd-party
    third_party: set[str] = set()
    known_missing_hits: set[str] = set()
    for imp in all_imports:
        if imp in _STDLIB or imp in _LOCAL_TOP_LEVEL:
            continue
        if imp in _KNOWN_MISSING:
            known_missing_hits.add(imp)
            continue
        third_party.add(imp)
    if known_missing_hits:
        print(f"[warn] known-missing (không block exe boot): "
              f"{', '.join(sorted(known_missing_hits))}", flush=True)
    print(f"[3/4] 3rd-party imports ({len(third_party)}):",
          ", ".join(sorted(third_party)), flush=True)

    # Load requirements-build.txt
    req_build = _parse_requirements(ROOT / "requirements-build.txt")
    print(f"[4/4] requirements-build.txt has {len(req_build)} pkgs:",
          ", ".join(sorted(req_build)), flush=True)
    print("", flush=True)

    # Match import → pip name
    missing: list[tuple[str, str]] = []
    for imp in sorted(third_party):
        pip_name = _IMPORT_TO_PIP.get(imp, imp)
        pip_norm = _norm(pip_name).split("[")[0]  # bỏ extras suffix
        if pip_norm in req_build:
            continue
        # Also check với tên import trực tiếp (nhiều case pip name = import name)
        if _norm(imp) in req_build:
            continue
        missing.append((imp, pip_name))

    if not missing:
        print("[PASS] Không có 3rd-party import nào thiếu trong requirements-build.txt", flush=True)
        return 0

    print(f"[FAIL] {len(missing)} import thiếu trong requirements-build.txt:", flush=True)
    for imp, pip_name in missing:
        print(f"  - import '{imp}' → pip pkg '{pip_name}'", flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
