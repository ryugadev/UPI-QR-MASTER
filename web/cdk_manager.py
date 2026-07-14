"""In-memory CDK UPI batch job manager."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from .cdk_upi_runner import CdkUpiError, run_cdk_upi_qr


JobStatus = Literal["queued", "running", "success", "error", "cancelled"]
_CDK_QR_DIR = Path(__file__).resolve().parents[1] / "runtime" / "cdk_qr"
_sse_mux = None
_log = logging.getLogger(__name__)


def set_sse_mux(mux) -> None:
    global _sse_mux  # noqa: PLW0603
    _sse_mux = mux


def _extract_email(session_data: dict[str, Any]) -> str | None:
    for key in ("email", "mail"):
        value = session_data.get(key)
        if isinstance(value, str) and "@" in value:
            return value.strip()
    for key in ("user", "account"):
        nested = session_data.get(key)
        if isinstance(nested, dict):
            value = nested.get("email")
            if isinstance(value, str) and "@" in value:
                return value.strip()
    return None


def _has_access_token(session_data: dict[str, Any]) -> bool:
    token = session_data.get("accessToken") or session_data.get("access_token")
    return isinstance(token, str) and bool(token.strip())


@dataclass
class CdkJob:
    id: str
    email: str
    session_data: dict[str, Any] = field(repr=False)
    cdk: str = field(repr=False)
    status: JobStatus = "queued"
    error: str | None = None
    amount: int | None = None
    qr_path: str | None = None
    qr_source: str | None = None
    payment_link: str | None = None
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    retry_count: int = 0
    log_lines: list[str] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict[str, Any]:
        end = self.finished_at or time.time()
        duration = (end - self.started_at) if self.started_at else None
        return {
            "id": self.id,
            "email": self.email,
            "status": self.status,
            "error": self.error,
            "amount": self.amount,
            "qr_source": self.qr_source,
            "payment_link": self.payment_link,
            "has_qr": bool(self.qr_path),
            "can_retry": self.status in ("error", "cancelled"),
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration": duration,
            "retry_count": self.retry_count,
            "log_count": len(self.log_lines),
        }


class CdkJobManager:
    """Queue CDK UPI jobs without leaking session JSON/CDK through SSE."""

    def __init__(self, *, max_concurrent: int = 1, job_timeout: float = 180.0) -> None:
        self.jobs: dict[str, CdkJob] = {}
        self._consumed_cdks: set[str] = set()
        self._pending: deque[str] = deque()
        self._tasks: dict[str, asyncio.Task] = {}
        self._max_concurrent = 1
        self._job_timeout = 180.0
        self.set_max_concurrent(max_concurrent)
        self.set_job_timeout(job_timeout)

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @property
    def job_timeout(self) -> float:
        return self._job_timeout

    def set_max_concurrent(self, n: int) -> None:
        if not isinstance(n, int) or isinstance(n, bool) or not (1 <= n <= 50):
            raise ValueError("max_concurrent phải trong [1, 50]")
        self._max_concurrent = n
        self._pump()

    def set_job_timeout(self, seconds: float) -> None:
        if not (60 <= float(seconds) <= 600):
            raise ValueError("job_timeout phải trong [60, 600]")
        self._job_timeout = float(seconds)

    def apply_settings(self, settings: dict[str, Any]) -> None:
        """Hydrate runtime configuration from the SQLite Settings Store."""
        if not isinstance(settings, dict):
            raise TypeError("settings phải là dict")
        if "cdk.job_timeout" in settings:
            self.set_job_timeout(float(settings["cdk.job_timeout"]))

    def _broadcast(self, event: dict[str, Any]) -> None:
        if _sse_mux is not None:
            _sse_mux.publish("cdk", event)

    def _broadcast_job(self, job: CdkJob) -> None:
        if self.jobs.get(job.id) is not job:
            return
        self._broadcast({"type": "job", "job": job.to_dict()})

    def _job_log(self, job: CdkJob, msg: str) -> None:
        if self.jobs.get(job.id) is not job:
            return
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        job.log_lines.append(line)
        if len(job.log_lines) > 2000:
            job.log_lines = job.log_lines[-2000:]
        self._broadcast({"type": "log", "job_id": job.id, "line": line})

    def _cleanup_qr(self, job: CdkJob) -> None:
        paths = {_CDK_QR_DIR / f"{job.id}.png"}
        if job.qr_path:
            paths.add(Path(job.qr_path))
        for path in paths:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                _log.warning("CdkMgr: unlink QR %s failed: %s", path, exc)

    def add_jobs(
        self,
        sessions: list[dict[str, Any]],
        *,
        cdks: list[str],
        job_timeout: float | None = None,
    ) -> list[CdkJob]:
        if not isinstance(sessions, list) or not sessions:
            raise ValueError("sessions phải là list JSON không rỗng")
        if not isinstance(cdks, list) or not cdks:
            raise ValueError("cdks phải là list không rỗng")
        if job_timeout is not None:
            self.set_job_timeout(float(job_timeout))

        clean_cdks = [str(value).strip() for value in cdks if str(value).strip()]
        pair_count = min(len(clean_cdks), len(sessions))
        if pair_count == 0:
            raise ValueError("không có cặp CDK/session hợp lệ")
        if pair_count > 50:
            raise ValueError("mỗi batch chỉ hỗ trợ tối đa 50 cặp CDK/session")
        if any(job.status in ("queued", "running") for job in self.jobs.values()):
            raise ValueError("batch CDK trước vẫn đang chạy; hãy Stop All trước")

        paired_cdks = clean_cdks[:pair_count]
        normalized_cdks = [value.casefold() for value in paired_cdks]
        if len(set(normalized_cdks)) != len(normalized_cdks):
            raise ValueError("CDK bị trùng trong batch; mỗi CDK chỉ được dùng một lượt")

        reserved_cdks = {
            job.cdk.casefold() for job in self.jobs.values()
        } | self._consumed_cdks
        already_reserved = next(
            (cdk for cdk in paired_cdks if cdk.casefold() in reserved_cdks),
            None,
        )
        if already_reserved is not None:
            raise ValueError("CDK đã được gán cho job khác hoặc đã sử dụng")

        # One browser flow per pasted CDK/session pair. This intentionally
        # overrides the old persisted manual cap for every new batch.
        self.set_max_concurrent(pair_count)

        existing = {
            j.email.lower() for j in self.jobs.values() if j.status != "cancelled"
        }
        out: list[CdkJob] = []
        for idx, (cdk_clean, session_data) in enumerate(
            zip(paired_cdks, sessions[:pair_count]), start=1
        ):
            jid = str(uuid.uuid4())
            if not isinstance(session_data, dict):
                job = CdkJob(
                    id=jid,
                    email=f"<invalid:{idx}>",
                    session_data={},
                    cdk=cdk_clean,
                    status="error",
                    error="session JSON phải là object",
                    finished_at=time.time(),
                )
                self.jobs[jid] = job
                out.append(job)
                self._broadcast_job(job)
                continue

            email = _extract_email(session_data)
            if not email:
                job = CdkJob(
                    id=jid,
                    email=f"<missing-email:{idx}>",
                    session_data=session_data,
                    cdk=cdk_clean,
                    status="error",
                    error="session JSON thiếu user.email/email",
                    finished_at=time.time(),
                )
                self.jobs[jid] = job
                out.append(job)
                self._broadcast_job(job)
                continue
            if email.lower() in existing:
                job = CdkJob(
                    id=jid,
                    email=email,
                    session_data=session_data,
                    cdk=cdk_clean,
                    status="error",
                    error="account đã có CDK job",
                    finished_at=time.time(),
                )
                self.jobs[jid] = job
                out.append(job)
                self._broadcast_job(job)
                continue
            existing.add(email.lower())

            if not _has_access_token(session_data):
                job = CdkJob(
                    id=jid,
                    email=email,
                    session_data=session_data,
                    cdk=cdk_clean,
                    status="error",
                    error="session JSON thiếu accessToken",
                    finished_at=time.time(),
                )
                self.jobs[jid] = job
                out.append(job)
                self._broadcast_job(job)
                continue

            job = CdkJob(id=jid, email=email, session_data=session_data, cdk=cdk_clean)
            self.jobs[jid] = job
            self._pending.append(jid)
            out.append(job)
            self._broadcast_job(job)

        self._pump()
        return out

    def _pump(self) -> None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        while len(self._tasks) < self._max_concurrent and self._pending:
            job_id = self._pending.popleft()
            job = self.jobs.get(job_id)
            if job is None or job.status != "queued":
                continue
            task = asyncio.create_task(self._run_job(job), name=f"cdk-job-{job.id}")
            self._tasks[job.id] = task
            task.add_done_callback(lambda t, jid=job.id: self._task_done(jid, t))

    def _task_done(self, job_id: str, task: asyncio.Task) -> None:
        self._tasks.pop(job_id, None)
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            job = self.jobs.get(job_id)
            if job is not None and job.status == "running":
                job.status = "error"
                job.error = f"{type(exc).__name__}: {exc}"
                job.finished_at = time.time()
                self._job_log(job, f"[fatal] {job.error}")
                self._broadcast_job(job)
        self._pump()

    async def _run_job(self, job: CdkJob) -> None:
        job.status = "running"
        job.error = None
        job.started_at = time.time()
        job.finished_at = None
        self._broadcast_job(job)
        self._job_log(job, "[start] Capybara access_token + UPI extraction")

        _CDK_QR_DIR.mkdir(parents=True, exist_ok=True)
        qr_out_path = _CDK_QR_DIR / f"{job.id}.png"
        try:
            result = await asyncio.wait_for(
                run_cdk_upi_qr(
                    email=job.email,
                    session_data=job.session_data,
                    cdk=job.cdk,
                    qr_out_path=qr_out_path,
                    log=lambda msg: self._job_log(job, msg),
                    headless=True,
                    timeout_ms=int(self._job_timeout * 1000),
                ),
                timeout=self._job_timeout + 10,
            )
            job.amount = result.amount
            job.qr_path = result.qr_path
            job.qr_source = result.qr_source
            job.payment_link = result.payment_link
            job.status = "success" if result.ok else "error"
            job.error = result.error
            job.finished_at = time.time()
            if job.status == "success":
                self._consumed_cdks.add(job.cdk.casefold())
            self._job_log(
                job,
                "[done] UPI QR ready" + (" + hosted link" if job.payment_link else ""),
            )
            self._broadcast_job(job)
        except asyncio.CancelledError:
            if self.jobs.get(job.id) is job:
                job.status = "cancelled"
                job.error = "cancelled"
                job.finished_at = time.time()
                self._job_log(job, "[cancelled]")
                self._broadcast_job(job)
            else:
                # remove_job() already made "remove" the final UI state.
                # Cleanup again after the runner has finished cancellation in
                # case a screenshot write completed concurrently with remove.
                self._cleanup_qr(job)
            raise
        except asyncio.TimeoutError:
            job.status = "error"
            job.error = f"timeout {self._job_timeout:.0f}s"
            job.finished_at = time.time()
            self._job_log(job, f"[fatal] {job.error}")
            self._broadcast_job(job)
        except CdkUpiError as exc:
            job.status = "error"
            job.error = str(exc)
            job.finished_at = time.time()
            self._job_log(job, f"[error] {exc}")
            self._broadcast_job(job)
        except Exception as exc:  # noqa: BLE001
            job.status = "error"
            job.error = f"{type(exc).__name__}: {exc}"
            job.finished_at = time.time()
            self._job_log(job, f"[fatal] {job.error}")
            self._broadcast_job(job)

    def list_jobs(self) -> list[dict[str, Any]]:
        return [j.to_dict() for j in self.jobs.values()]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        job = self.jobs.get(job_id)
        return job.to_dict() if job else None

    def get_log(self, job_id: str) -> list[str]:
        job = self.jobs.get(job_id)
        return list(job.log_lines) if job else []

    def get_qr_path(self, job_id: str) -> Path | None:
        job = self.jobs.get(job_id)
        if not job or not job.qr_path:
            return None
        path = Path(job.qr_path)
        if not path.exists() or not path.is_file():
            return None
        return path

    async def retry_job(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if job is None or job.status not in ("error", "cancelled"):
            return False
        self._cleanup_qr(job)
        job.status = "queued"
        job.error = None
        job.amount = None
        job.qr_path = None
        job.qr_source = None
        job.payment_link = None
        job.started_at = None
        job.finished_at = None
        job.retry_count += 1
        job.log_lines.clear()
        self._pending.append(job.id)
        self._broadcast_job(job)
        self._job_log(job, f"[retry] retry_count={job.retry_count}")
        self._pump()
        return True

    async def stop_all(self) -> int:
        stopped = 0
        self._pending.clear()
        for job in self.jobs.values():
            if job.status == "queued":
                job.status = "cancelled"
                job.error = "cancelled"
                job.finished_at = time.time()
                stopped += 1
                self._broadcast_job(job)
        tasks = list(self._tasks.items())
        for job_id, task in tasks:
            job = self.jobs.get(job_id)
            if job and job.status == "running":
                stopped += 1
            task.cancel()
        if tasks:
            await asyncio.gather(
                *(task for _job_id, task in tasks), return_exceptions=True
            )
        return stopped

    def clear_finished(self) -> int:
        removed = 0
        for job_id, job in list(self.jobs.items()):
            if job.status in ("success", "error", "cancelled"):
                self._cleanup_qr(job)
                self.jobs.pop(job_id, None)
                removed += 1
        if removed:
            self._broadcast({"type": "clear_finished", "removed": removed})
        return removed

    async def clear_all(self) -> int:
        await self.stop_all()
        removed = len(self.jobs)
        for job in self.jobs.values():
            self._cleanup_qr(job)
        self.jobs.clear()
        self._pending.clear()
        if removed:
            self._broadcast({"type": "clear_all", "removed": removed})
        return removed

    def remove_job(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if job is None:
            return False
        task = self._tasks.get(job_id)
        if task is not None:
            task.cancel()
        self._pending = deque(jid for jid in self._pending if jid != job_id)
        self.jobs.pop(job_id, None)
        self._cleanup_qr(job)
        self._broadcast({"type": "remove", "job_id": job_id})
        # A running cancelled task remains counted until its done callback so
        # the configured concurrency cap is never temporarily exceeded.
        self._pump()
        return True

    def shutdown(self) -> None:
        self._pending.clear()
        for task in list(self._tasks.values()):
            task.cancel()
        self._tasks.clear()


_CDK_MANAGER: CdkJobManager | None = None


def get_cdk_manager() -> CdkJobManager:
    global _CDK_MANAGER  # noqa: PLW0603
    if _CDK_MANAGER is None:
        _CDK_MANAGER = CdkJobManager()
    return _CDK_MANAGER
