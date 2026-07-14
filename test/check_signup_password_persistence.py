"""Verify signup retry keeps the same generated password.

Bug covered:
- Web JobManager used to let run_signup() generate password internally.
  If /register succeeded but OTP/mailbox failed, retry generated a different
  password and hit "account already exists — password mismatch".
- AutoRegRunner had the same per-attempt random-password pattern when default
  password was empty.
"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _compile(rel: str) -> str:
    text = _read(rel)
    compile(text, str(ROOT / rel), "exec")
    return text


def _assert_contains(text: str, needle: str, label: str) -> None:
    if needle not in text:
        raise AssertionError(f"missing {label}: {needle}")


def check_manager_password_snapshot() -> None:
    src = _compile("web/manager.py")
    _assert_contains(src, "from random_profile import random_password", "manager random_password import")
    _assert_contains(src, "prepared_password = (", "prepared password snapshot")
    _assert_contains(
        src,
        'self._persist_status(job, "running", password=prepared_password)',
        "persist password before external signup",
    )
    _assert_contains(src, "job.password = prepared_password", "store password in memory")
    _assert_contains(src, "password=job.password,", "build request with persisted password")
    if "password=job.password or getattr(job, '_default_password', None)" in src:
        raise AssertionError("manager still has retry path that can re-resolve password")


def check_autoreg_password_snapshot() -> None:
    src = _compile("autoreg/runner.py")
    _assert_contains(src, "from random_profile import random_password", "autoreg random_password import")
    _assert_contains(
        src,
        "signup_password = self._config.default_password or random_password()",
        "autoreg per-email password snapshot",
    )
    _assert_contains(src, "password=signup_password,", "autoreg build request stable password")
    if "password=self._config.default_password or None" in src:
        raise AssertionError("autoreg still rebuilds password from config per attempt")


def check_output_no_false_no_2fa() -> None:
    src = _read("web/static/app.js")
    _assert_contains(
        src,
        "if (password && j.has_session_path)",
        "UI no_2fa requires session_path",
    )


def main() -> None:
    check_manager_password_snapshot()
    check_autoreg_password_snapshot()
    check_output_no_false_no_2fa()
    print("OK: signup password is snapshotted/persisted across retries")


if __name__ == "__main__":
    main()
