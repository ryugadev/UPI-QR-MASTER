"""Smoke check cho Nick Plus stock + UPI run_until_plus wiring.

Chạy: python3 test/check_nick_plus_feature.py
"""
from __future__ import annotations

import ast
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _check_ast() -> None:
    files = [
        "db/schema.py",
        "db/repositories.py",
        "db/__init__.py",
        "web/manager.py",
        "web/server.py",
        "web/telegram_notifier.py",
    ]
    for rel in files:
        ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
    print("[PASS] AST parse modified Python files")


def _check_repo() -> None:
    from db.engine import DatabaseEngine
    from db.repositories import NickPlusRepository

    with tempfile.TemporaryDirectory() as tmp:
        engine = DatabaseEngine(Path(tmp) / "nick-plus.db")
        try:
            repo = NickPlusRepository(engine)
            result = repo.add_many(
                [
                    {
                        "email": "A@Example.com",
                        "password": "p1",
                        "secret": "s1",
                        "source_job_id": "job-a",
                    },
                    {
                        "email": "a@example.com",
                        "password": "p1-new",
                        "secret": "s1-new",
                        "source_job_id": "job-a2",
                    },
                    {
                        "email": "b@example.com",
                        "password": "p2",
                        "secret": None,
                        "source_job_id": "job-b",
                    },
                ],
                source="upi",
            )
            assert result["inserted"] == 2, result
            assert result["updated"] == 1, result
            assert repo.summary() == {"total": 2, "available": 2, "taken": 0}
            assert [row["email"] for row in repo.list_available(search="B@")] == [
                "b@example.com"
            ]

            taken_result = repo.take(1)
            taken = taken_result["rows"]
            assert taken_result["operation_id"], taken_result
            assert len(taken) == 1, taken
            assert taken[0]["email"] == "a@example.com", taken
            assert repo.summary() == {"total": 2, "available": 1, "taken": 1}

            history = repo.list_history()
            assert history and history[0]["action"] == "take", history
            filtered_history = repo.list_history(search="take")
            assert filtered_history and filtered_history[0]["action"] == "take", filtered_history
            undo = repo.undo_take(taken_result["operation_id"])
            assert undo["restored"] == 1, undo
            assert repo.summary() == {"total": 2, "available": 2, "taken": 0}

            removed = repo.clear_taken()
            assert removed == 0, removed
            assert repo.summary() == {"total": 2, "available": 2, "taken": 0}
        finally:
            engine.close()
    print("[PASS] NickPlusRepository unique/add/take/history/undo")


def _check_settings_key() -> None:
    from db.repositories import RepositoryError, _validate_type_constraint

    _validate_type_constraint("upi.run_until_plus", True)
    _validate_type_constraint("upi.run_until_plus", False)
    try:
        _validate_type_constraint("upi.run_until_plus", "yes")
    except RepositoryError:
        print("[PASS] upi.run_until_plus setting validation")
        return
    raise AssertionError("upi.run_until_plus accepted non-bool")


def _check_static_wiring() -> None:
    index_html = (ROOT / "web/static/index.html").read_text(encoding="utf-8")
    upi_js = (ROOT / "web/static/upi.js").read_text(encoding="utf-8")
    required_html = [
        'data-tab="nick-plus"',
        'id="tab-nick-plus"',
        "upi-run-until-plus-toggle",
        "nick-plus-import-upi",
        "nick-plus-manual-input",
        "nick-plus-take-custom",
        "nick-plus-output",
        "nick-plus-history",
        "nick-plus-preview",
        "nick-plus-search",
        "nick-plus-export",
        "nick-plus-history-search",
        "nick-plus-undo-last",
        "nick-plus-open-session",
        'data-count="all"',
    ]
    required_js = [
        "/api/nick-plus/import-upi",
        "/api/nick-plus/manual",
        "/api/nick-plus/take",
        "/api/nick-plus/export",
        "/api/nick-plus/history/undo",
        "/api/session/jobs",
        "run_until_plus",
        "accountEmail",
        "scheduleNickPlusRefresh",
        "removeEmailsFromUpiInput",
        "appendToSessionInput",
        "renderNickPlusPreview",
        "activateTab('session')",
    ]
    missing_html = [needle for needle in required_html if needle not in index_html]
    missing_js = [needle for needle in required_js if needle not in upi_js]
    assert not missing_html, missing_html
    assert not missing_js, missing_js
    print("[PASS] static Nick Plus wiring markers")


def main() -> int:
    _check_ast()
    _check_repo()
    _check_settings_key()
    _check_static_wiring()
    print("[OK] Nick Plus feature smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
