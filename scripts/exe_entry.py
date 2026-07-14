"""PyInstaller entrypoint cho `GSH.exe`.

**All-in-one:** exe bundle đầy đủ Chromium (Playwright) + Firefox (Camoufox)
+ Python runtime + toàn bộ deps. Mở exe là chạy — không cài đặt thêm.

**Windowed mode** (``console=False`` trong ``gsh.spec``) — double-click exe
KHÔNG hiện cmd đen. Trade-off:

  * Không có console → stdout/stderr redirect sang ``runtime/gsh.log``.
  * User không thấy "server đang chạy" → auto-launch **Chromium bundled**
    (không dùng default browser) trong mode ``--app=<url>`` — cửa sổ độc
    lập, không tab bar, giống PWA. Token đã gắn URL.
  * Dừng server: đóng Chromium window → process GSH.exe vẫn chạy → user
    kill qua Task Manager. (Tự động follow-close có thể làm sau.)

**Flow khởi động (theo thứ tự BẮT BUỘC):**

  1. Chuyển cwd về thư mục exe (SQLite DB persist cạnh exe).
  2. Redirect stdout/stderr → file log (windowed mode không có console).
  3. Set ``PLAYWRIGHT_BROWSERS_PATH`` trỏ vào Chromium bundled.
  4. **Monkey-patch ``camoufox.pkgman.INSTALL_DIR``** trỏ vào Firefox
     bundled — PHẢI làm TRƯỚC khi bất kỳ code camoufox load.
  5. Enforce expire date.
  6. Nếu argv rỗng → set default = ``web`` + lên lịch launch Chromium.
  7. Forward sang typer CLI.

User vẫn có thể pass argv để override:

    GSH.exe web --port 9000          # override port (browser vẫn tự mở)
    GSH.exe pool-status pool.txt     # subcommand khác (không mở browser)
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

# Default bind cho double-click flow. Phải khớp default của cli.web_cmd
# (host=127.0.0.1, port=8083). Nếu đổi 1 chỗ, đổi cả 2.
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 8083
_BROWSER_OPEN_DELAY_SEC = 2.5


def _resource_path(rel: str) -> Path:
    """Resolve path tới resource bundled với exe.

    PyInstaller --onefile: resource extract ra ``sys._MEIPASS`` (temp dir).
    Dev mode: relative tới script này.
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parent.parent / rel


def _exe_dir() -> Path:
    """Thư mục chứa exe (persist runtime data — DB, log, state).

    Khác với ``_MEIPASS`` (temp dir, bị xoá khi exit).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _setup_runtime_dir() -> Path:
    """Chuyển cwd sang thư mục exe để SQLite DB / QR cache persist ổn định.

    Trả về path ``runtime/`` cạnh exe (tạo nếu chưa có).
    """
    exe_dir = _exe_dir()
    if getattr(sys, "frozen", False):
        os.chdir(exe_dir)
    runtime = exe_dir / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    return runtime


def _redirect_stdio_to_logfile(runtime_dir: Path) -> None:
    """Windowed mode (console=False) không có stdout/stderr thật.

    Redirect cả 2 sang ``runtime/gsh.log`` (append, line-buffered) để user
    debug. Chỉ redirect khi frozen — dev mode giữ terminal thường.
    """
    if not getattr(sys, "frozen", False):
        return

    log_path = runtime_dir / "gsh.log"
    try:
        stream = open(log_path, "a", encoding="utf-8", buffering=1, errors="replace")
    except Exception:
        return

    sys.stdout = stream
    sys.stderr = stream

    import datetime
    stream.write(f"\n{'=' * 60}\n")
    stream.write(f"GSH start {datetime.datetime.now().isoformat(timespec='seconds')}\n")
    stream.write(f"{'=' * 60}\n")
    stream.flush()


def _setup_playwright_browsers_path() -> None:
    """Trỏ Playwright vào Chromium bundled cùng exe."""
    bundled = _resource_path("playwright-browsers")
    if bundled.is_dir():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(bundled)


def _setup_camoufox_cache_dir(runtime_dir: Path) -> None:
    """Trỏ ``camoufox.pkgman.INSTALL_DIR`` về ``runtime/camoufox-cache/``
    cạnh exe (portable).

    Camoufox binary KHÔNG bundled trong exe để giảm size (~220 MB).
    Lần đầu user click Reg, ``camoufox.pkgman.camoufox_path()`` tự trigger
    ``CamoufoxFetcher().install()`` — download Firefox stealth + GeoIP
    + uBlock addon (~220 MB tổng) vào folder này. Các lần sau: cache hit,
    launch ngay.

    Portable: user copy exe kèm ``runtime/`` là dùng ở máy khác không cần
    re-download.

    Camoufox không hỗ trợ env var override → phải monkey-patch attribute
    module-level. Setup này PHẢI làm TRƯỚC khi bất kỳ code camoufox load
    (import trong browser_phase / signup lazy).
    """
    cache_dir = runtime_dir / "camoufox-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    try:
        import camoufox.pkgman as _pkg
        _pkg.INSTALL_DIR = cache_dir
        # Log tình trạng để user biết có cần chờ download không.
        has_content = any(cache_dir.iterdir())
        status = "ready" if has_content else "empty (se download lan dau Reg)"
        print(f"[exe_entry] camoufox cache: {cache_dir} [{status}]", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[exe_entry] camoufox setup failed: {type(exc).__name__}: {exc}",
              flush=True)


def _find_bundled_chromium() -> Path | None:
    """Tìm Chromium executable trong ``playwright-browsers/`` bundled.

    Playwright layout Windows:
        chromium-<rev>/chrome-win/chrome.exe
    Bỏ qua ``chromium_headless_shell-*`` — headless không có UI, không
    dùng để user tương tác.
    """
    base = _resource_path("playwright-browsers")
    if not base.is_dir():
        return None

    for chromium_dir in sorted(base.glob("chromium-*")):
        # Không match chromium_headless_shell-*
        if chromium_dir.name.startswith("chromium_headless_shell"):
            continue
        # Windows layout
        chrome_exe = chromium_dir / "chrome-win" / "chrome.exe"
        if chrome_exe.is_file():
            return chrome_exe
        # Linux layout (dev test)
        chrome_lin = chromium_dir / "chrome-linux" / "chrome"
        if chrome_lin.is_file():
            return chrome_lin
        # macOS layout (dev test)
        chrome_mac = chromium_dir / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium"
        if chrome_mac.is_file():
            return chrome_mac

    return None


def _parse_port_from_argv() -> int:
    """Best-effort đọc ``--port <N>`` từ argv để mở đúng URL."""
    argv = sys.argv[1:]
    for i, tok in enumerate(argv):
        if tok in ("--port", "-p") and i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                break
        if tok.startswith("--port="):
            try:
                return int(tok.split("=", 1)[1])
            except ValueError:
                break
    return _DEFAULT_PORT


def _launch_chromium_app(url: str, runtime_dir: Path) -> bool:
    """Mở URL trong Chromium bundled, app mode (cửa sổ riêng, không tab bar).

    Args:
        url: URL đích (đã có ``?token=…``).
        runtime_dir: Folder ``runtime/`` cạnh exe (chứa user-data-dir riêng
            để không đụng profile Chrome/Edge hệ thống của user).

    Returns:
        True nếu spawn thành công, False nếu Chromium bundled không tìm
        thấy (caller sẽ fallback sang ``webbrowser.open``).
    """
    chrome = _find_bundled_chromium()
    if chrome is None:
        print("[exe_entry] Chromium bundled không tìm thấy", flush=True)
        return False

    # User data dir riêng — cạnh exe, persist qua các lần chạy (lưu cookie,
    # session state). Nếu user muốn "reset" chỉ cần xoá folder này.
    user_data = runtime_dir / "chromium-profile"
    user_data.mkdir(parents=True, exist_ok=True)

    args = [
        str(chrome),
        f"--user-data-dir={user_data}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=TranslateUI,ChromeWhatsNewUI",
        "--disable-background-networking",
        "--disable-sync",
        f"--app={url}",  # PWA-like: cửa sổ riêng, không omnibox/tab bar
    ]
    try:
        # Popen: fire-and-forget, không block. Không stdout/stderr redirect
        # — Chromium ghi vào null tự nó handle.
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=False,  # Windows: cần False để không block
        )
        print(f"[exe_entry] launched Chromium bundled -> {url}", flush=True)
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[exe_entry] Chromium launch failed: {type(exc).__name__}: {exc}",
              flush=True)
        return False


def _schedule_browser_open(port: int, runtime_dir: Path) -> None:
    """Lên lịch mở URL sau khi uvicorn bind port.

    Ưu tiên Chromium bundled (all-in-one UX). Nếu fail → fallback
    ``webbrowser.open`` (default browser hệ thống).

    Delay ``_BROWSER_OPEN_DELAY_SEC`` = compromise giữa "chờ uvicorn ready"
    (~1-2s cho cold start Python trong onefile exe) và "user không sốt
    ruột". Nếu server chưa ready khi browser open — Chrome retry connect.
    """
    def _open() -> None:
        try:
            # Import lazy để Timer callback không block main import chain.
            from web.auth import get_token  # type: ignore[import-not-found]
            token = get_token()
            url = f"http://127.0.0.1:{port}/?token={token}"

            # 1. Prefer Chromium bundled (--app mode)
            if _launch_chromium_app(url, runtime_dir):
                return

            # 2. Fallback: default browser hệ thống
            import webbrowser
            webbrowser.open(url, new=2, autoraise=True)
            print(f"[exe_entry] fallback webbrowser.open {url}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[exe_entry] browser open failed: {type(exc).__name__}: {exc}",
                  flush=True)

    t = threading.Timer(_BROWSER_OPEN_DELAY_SEC, _open)
    t.daemon = True
    t.start()


def main() -> None:
    runtime_dir = _setup_runtime_dir()
    _redirect_stdio_to_logfile(runtime_dir)

    # 1. Bundled Chromium (đã có sẵn trong exe) + Camoufox cache path
    # (folder cạnh exe, download on-demand). PHẢI làm trước khi bất kỳ
    # module camoufox / playwright load.
    _setup_playwright_browsers_path()
    _setup_camoufox_cache_dir(runtime_dir)

    # 2. Expire check
    from _expire_check import enforce_expiry  # type: ignore[import-not-found]
    enforce_expiry()

    # 3. Default args + auto-launch Chromium
    if len(sys.argv) <= 1:
        sys.argv = [sys.argv[0], "web"]
        _schedule_browser_open(_DEFAULT_PORT, runtime_dir)
    elif len(sys.argv) >= 2 and sys.argv[1] == "web":
        _schedule_browser_open(_parse_port_from_argv(), runtime_dir)

    # 4. Forward sang typer CLI
    from cli import app  # type: ignore[import-not-found]
    app()


if __name__ == "__main__":
    main()
