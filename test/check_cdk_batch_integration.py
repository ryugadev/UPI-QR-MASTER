"""Verify CDK batch backend, routes, Settings tab enum, and frontend hooks."""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import re
import subprocess
import sys
import traceback
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PYTHON_TARGETS = [
    ROOT / "web" / "cdk_upi_runner.py",
    ROOT / "web" / "cdk_manager.py",
    ROOT / "web" / "server.py",
    ROOT / "web" / "sse_mux.py",
    ROOT / "db" / "repositories.py",
]


def check_python_syntax() -> None:
    for path in PYTHON_TARGETS:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _load_manager_module():
    sys.path.insert(0, str(ROOT))
    package = types.ModuleType("web")
    package.__path__ = [str(ROOT / "web")]
    sys.modules["web"] = package
    spec = importlib.util.spec_from_file_location(
        "web.cdk_manager", ROOT / "web" / "cdk_manager.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["web.cdk_manager"] = module
    spec.loader.exec_module(module)
    return module


def check_manager_contract() -> None:
    module = _load_manager_module()
    CdkJobManager = module.CdkJobManager

    manager = CdkJobManager(max_concurrent=1, job_timeout=180)
    sessions = [
        {"accessToken": "private-token-a", "user": {"email": "a@example.com"}},
        {"access_token": "private-token-b", "email": "b@example.com"},
        {"user": {"email": "missing-token@example.com"}},
        {"accessToken": "private-token-without-email"},
    ]
    jobs = manager.add_jobs(
        sessions,
        cdks=["UPI-LINK-A", "UPI-LINK-B", "UPI-LINK-C", "UPI-LINK-D", "EXTRA"],
    )
    assert len(jobs) == 4
    assert manager.max_concurrent == 4
    assert [job.status for job in jobs].count("queued") == 2
    assert [job.status for job in jobs].count("error") == 2
    duplicate_manager = CdkJobManager()
    try:
        duplicate_manager.add_jobs(
            sessions[:2],
            cdks=["UPI-LINK-DUP", "upi-link-dup"],
        )
    except ValueError as exc:
        assert "CDK bị trùng" in str(exc)
    else:
        raise AssertionError("duplicate CDK batch must fail fast")
    for job in jobs:
        public = job.to_dict()
        assert "session_data" not in public
        assert "cdk" not in public
        serialized = repr(public)
        for secret in (
            "private-token-a",
            "private-token-b",
            "private-token-without-email",
            "PK-COMMON",
            "UPI-LINK-A",
            "UPI-LINK-B",
            "UPI-LINK-C",
            "UPI-LINK-D",
        ):
            assert secret not in serialized
    manager.shutdown()


def check_manager_async_contract() -> None:
    async def scenario() -> None:
        module = _load_manager_module()
        original_runner = module.run_cdk_upi_qr
        original_mux = module._sse_mux
        events: list[dict] = []

        class CaptureMux:
            def publish(self, channel: str, event: dict) -> None:
                events.append({**event, "channel": channel})

        async def fake_runner(**kwargs):
            await asyncio.sleep(0.01)
            return types.SimpleNamespace(
                ok=True,
                amount=0,
                qr_path=str(kwargs["qr_out_path"]),
                qr_source="capybara_qr",
                payment_link="https://payments.example/upi/ready",
                error=None,
            )

        module.run_cdk_upi_qr = fake_runner
        module.set_sse_mux(CaptureMux())
        manager = module.CdkJobManager(max_concurrent=2, job_timeout=60)
        try:
            sessions = [
                {
                    "accessToken": f"async-private-{index}",
                    "email": f"async-{index}@example.com",
                }
                for index in range(3)
            ]
            jobs = manager.add_jobs(
                sessions,
                cdks=["UPI-LINK-ASYNC-1", "UPI-LINK-ASYNC-2", "UPI-LINK-ASYNC-3"],
            )
            await asyncio.sleep(0)
            assert [job.status for job in jobs].count("running") == 3
            assert [job.status for job in jobs].count("queued") == 0

            for _ in range(100):
                if all(job.status == "success" for job in jobs):
                    break
                await asyncio.sleep(0.01)
            assert all(job.status == "success" for job in jobs)
            assert all(
                job.payment_link == "https://payments.example/upi/ready" for job in jobs
            )
            assert all(not job.to_dict()["can_retry"] for job in jobs)
            assert not await manager.retry_job(jobs[0].id)
            assert await manager.stop_all() == 0

            serialized_events = repr(events)
            assert "UPI-LINK-ASYNC" not in serialized_events
            for index in range(3):
                assert f"async-private-{index}" not in serialized_events
            assert any(
                event.get("channel") == "cdk" and event.get("type") == "job"
                for event in events
            )

            events.clear()

            async def slow_runner(**_kwargs):
                await asyncio.Event().wait()

            module.run_cdk_upi_qr = slow_runner
            removed_job = manager.add_jobs(
                [{"accessToken": "remove-private", "email": "remove@example.com"}],
                cdks=["UPI-LINK-REMOVE-PRIVATE"],
            )[0]
            for _ in range(10):
                if removed_job.status == "running":
                    break
                await asyncio.sleep(0)
            assert removed_job.status == "running"
            assert manager.remove_job(removed_job.id)
            await asyncio.sleep(0)
            assert removed_job.id not in manager.jobs
            remove_index = next(
                index
                for index, event in enumerate(events)
                if event.get("type") == "remove"
                and event.get("job_id") == removed_job.id
            )
            assert not any(
                event.get("type") == "job"
                and event.get("job", {}).get("id") == removed_job.id
                for event in events[remove_index + 1 :]
            ), "removed running job emitted a ghost job event after remove"
        finally:
            await manager.stop_all()
            manager.shutdown()
            module.run_cdk_upi_qr = original_runner
            module.set_sse_mux(original_mux)

    asyncio.run(scenario())


def check_server_routes() -> None:
    tree = ast.parse((ROOT / "web" / "server.py").read_text(encoding="utf-8"))
    routes: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(
                decorator.func, ast.Attribute
            ):
                continue
            method = decorator.func.attr
            if method not in {"get", "post", "delete"} or not decorator.args:
                continue
            path_arg = decorator.args[0]
            if isinstance(path_arg, ast.Constant) and isinstance(path_arg.value, str):
                routes.add((method, path_arg.value))
    expected = {
        ("get", "/api/cdk/jobs"),
        ("get", "/api/cdk/jobs/{job_id}"),
        ("get", "/api/cdk/jobs/{job_id}/log"),
        ("get", "/api/cdk/jobs/{job_id}/qr"),
        ("post", "/api/cdk/jobs"),
        ("post", "/api/cdk/jobs/{job_id}/retry"),
        ("delete", "/api/cdk/jobs/{job_id}"),
        ("post", "/api/cdk/jobs/stop-all"),
        ("post", "/api/cdk/jobs/clear-finished"),
        ("post", "/api/cdk/jobs/clear-all"),
        ("get", "/api/cdk/config"),
        ("post", "/api/cdk/config"),
    }
    assert expected <= routes, f"missing routes: {expected - routes}"


def check_server_lifecycle_and_sse() -> None:
    server = (ROOT / "web" / "server.py").read_text(encoding="utf-8")
    sse_mux = (ROOT / "web" / "sse_mux.py").read_text(encoding="utf-8")
    assert "set_cdk_sse_mux(_sse_mux)" in server
    assert 'register_snapshot("cdk"' in server
    assert "get_cdk_manager()" in server
    assert "await get_cdk_manager().stop_all()" in server
    assert re.search(r"CHANNEL_ORDER\s*=.*?\bcdk\b", sse_mux, re.DOTALL)


def check_browser_packaging() -> None:
    runner = (ROOT / "web" / "cdk_upi_runner.py").read_text(encoding="utf-8")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    normalized = dockerfile.replace("\\\n", " ")
    assert "pw.firefox.launch" in runner, (
        "CDK runner must use the Firefox browser already packaged by Docker"
    )
    assert re.search(r"playwright\s+install\b[^\n]*\bfirefox\b", normalized), (
        "Docker builder does not install Playwright Firefox"
    )
    assert re.search(r"playwright\s+install-deps\b[^\n]*\bfirefox\b", normalized), (
        "Docker runtime does not install Firefox shared libraries"
    )
    assert 'CAPYBARA_UPI_URL = "https://pix.capybara.cv/dev/upi"' in runner
    assert "_extract_access_token(session_data)" in runner
    for selector in ("#raw", "#token", "#cdkCode", "#goBtn", "#resultCard", "#qrImg"):
        assert selector in runner


def check_frontend_and_settings() -> None:
    index = (ROOT / "web" / "static" / "index.html").read_text(encoding="utf-8")
    cdk_js = (ROOT / "web" / "static" / "cdk.js").read_text(encoding="utf-8")
    assert 'data-tab="cdk"' in index
    assert 'id="tab-cdk"' in index
    assert 'id="cdk-file-input"' in index and "multiple" in index
    assert (
        '<textarea class="combo-textarea cdk-code-input" id="cdk-code-input"' in index
    )
    assert 'id="cdk-concurrency"' not in index
    assert 'src="/static/cdk.js' in index
    assert "cdks" in cdk_js and "sessions" in cdk_js
    assert "const pairCount = Math.min(cdks.length, sessions.length)" in cdk_js
    assert "job.can_retry" in cdk_js
    assert "job.payment_link" in cdk_js
    assert "Settings.get(configKeys.jobTimeout)" in cdk_js
    assert "Settings.save(key, value, authToken())" in cdk_js
    assert "api('/api/cdk/config'" in cdk_js
    assert "for (const job of result.jobs || []) applyJob(job)" in cdk_js

    sys.path.insert(0, str(ROOT))
    from db.repositories import _EXACT_KEYS, _validate_type_constraint

    _validate_type_constraint("ui.active_tab", "cdk")
    _validate_type_constraint("ui.active_tab", "nick-plus")
    _validate_type_constraint("cdk.job_timeout", 180)
    assert "cdk.job_timeout" in _EXACT_KEYS
    assert "cdk.max_concurrent" not in _EXACT_KEYS


def check_javascript_syntax() -> None:
    result = subprocess.run(
        ["node", "--check", str(ROOT / "web" / "static" / "cdk.js")],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr or result.stdout)


def main() -> int:
    checks = [
        ("python syntax", check_python_syntax),
        ("manager contract", check_manager_contract),
        ("manager async contract", check_manager_async_contract),
        ("server routes", check_server_routes),
        ("server lifecycle/SSE", check_server_lifecycle_and_sse),
        ("browser packaging", check_browser_packaging),
        ("frontend/settings", check_frontend_and_settings),
        ("javascript syntax", check_javascript_syntax),
    ]
    failed = 0
    for label, check in checks:
        try:
            check()
            print(f"[PASS] {label}", flush=True)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"[FAIL] {label}: {type(exc).__name__}: {exc}", flush=True)
            traceback.print_exc()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
