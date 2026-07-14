"""Verify iCloud v3 reset-password mail mode wiring.

Static/import checks only; no browser or network calls.
"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_LINE = (
    "slicer.boules7g+jvx35@icloud.com|"
    "https://icloud-cf-mail-v2.n5pskgzs9g.workers.dev/readmail/TOKEN/data"
)


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _compile(rel: str) -> str:
    text = _read(rel)
    compile(text, str(ROOT / rel), "exec")
    return text


def check_static_wiring() -> None:
    models = _compile("models.py")
    mail_modes = _compile("web/mail_modes.py")
    signup = _compile("signup.py")
    browser = _compile("browser_phase.py")
    manager = _compile("web/manager.py")

    assert 'pattern="^(signup|reset_password)$"' in models
    assert "ICLOUD_V3_RESET_PASSWORD_MODE" in mail_modes
    assert 'id="icloud_v3_reset_password"' in mail_modes
    assert 'account_flow="reset_password"' in mail_modes
    assert "ICLOUD_V3_RESET_PASSWORD_MODE.id: ICLOUD_V3_RESET_PASSWORD_MODE" in mail_modes
    assert "email, api_url = IcloudV3Provider.parse_line(parsed.raw)" in mail_modes
    assert "reg_mode=\"browser\"" in mail_modes
    assert 'request.account_flow == "reset_password"' in signup
    assert "_drive_password_reset_flow" in browser
    assert 'request.account_flow == "reset_password"' in browser
    assert "if forgot_clicked and await _is_reset_password_form(page)" in browser
    assert "existing_keys" in manager and "dedup_key = (parsed.email.lower(), spec.id)" in manager


def main() -> None:
    check_static_wiring()
    print("OK: iCloud v3 reset-password mode wired")


if __name__ == "__main__":
    main()
