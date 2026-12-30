from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import threading
import traceback
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.errors import AquilaError
from app.db.session import get_session_factory
from app.models.entities import Job

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobContext:
    """
    Cooperative + preemptive subprocess context passed to workers for progress,
    heartbeats, child process registration/termination, and atomic artifact writes.
    """

    def __init__(self, job_id: str, worker_id: str, manager: "JobManager | None" = None) -> None:
        self.job_id = job_id
        self.worker_id = worker_id
        self._manager = manager

    def register_subprocess(self, proc: subprocess.Popen[Any]) -> None:
        if self._manager is not None:
            self._manager._register_proc(self.job_id, proc)

    def unregister_subprocess(self, proc: subprocess.Popen[Any]) -> None:
        if self._manager is not None:
            self._manager._unregister_proc(self.job_id, proc)

    def update_progress(self, progress: int, stage: str | None = None) -> None:
        factory = get_session_factory()
        with factory() as db:
            job = db.get(Job, self.job_id)
            if job is None:
                return
            if job.status == "CANCEL_REQUESTED":
                raise InterruptedError("Job cancellation requested by user.")
            job.progress = max(0, min(100, int(progress)))
            if stage:
                res = dict(job.result_json or {})
                res["_stage"] = stage
                job.result_json = res
            job.heartbeat_at = utcnow()
            db.commit()

    def check_cancelled(self) -> None:
        factory = get_session_factory()
        with factory() as db:
            job = db.get(Job, self.job_id)
            if job and job.status == "CANCEL_REQUESTED":
                raise InterruptedError("Job cancellation requested by user.")

    @staticmethod
    def atomic_write_bytes(target_path: Path, data: bytes) -> Path:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), prefix=".tmp_aquila_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            shutil.move(tmp_name, str(target_path))
        finally:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
        return target_path

    @staticmethod
    def atomic_write_text(target_path: Path, content: str) -> Path:
        return JobContext.atomic_write_bytes(target_path, content.encode("utf-8"))


class JobManager:
    def __init__(self, max_workers: int = 3) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="aquila-worker")
        self._proc_lock = threading.Lock()
        self._active_procs: dict[str, set[subprocess.Popen[Any]]] = {}

    def _register_proc(self, job_id: str, proc: subprocess.Popen[Any]) -> None:
        with self._proc_lock:
            self._active_procs.setdefault(job_id, set()).add(proc)

    def _unregister_proc(self, job_id: str, proc: subprocess.Popen[Any]) -> None:
        with self._proc_lock:
            procs = self._active_procs.get(job_id)
            if procs:
                procs.discard(proc)
                if not procs:
                    self._active_procs.pop(job_id, None)

    def _terminate_job_subprocesses(self, job_id: str) -> int:
        with self._proc_lock:
            procs = list(self._active_procs.pop(job_id, set()))
        killed = 0
        for proc in procs:
            if proc.poll() is None:
                try:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            capture_output=True,
                            timeout=5,
                            check=False,
                        )
                    else:
                        proc.terminate()
                    killed += 1
                except Exception:
                    try:
                        proc.kill()
                        killed += 1
                    except Exception:
                        pass
        return killed

    def recover_stale_jobs(self, db: Session, stale_after_seconds: int = 900) -> int:
        cutoff = utcnow() - timedelta(seconds=stale_after_seconds)
        rows = db.scalars(select(Job).where(Job.status == "RUNNING")).all()
        recovered = 0
        for job in rows:
            hb = job.heartbeat_at or job.started_at or job.created_at
            if hb.tzinfo is None:
                hb = hb.replace(tzinfo=timezone.utc)
            if hb < cutoff:
                job.status = "FAILED"
                job.error_code = "WORKER_HEARTBEAT_EXPIRED"
                job.error_message = "Job marked FAILED during recovery because worker heartbeat expired."
                job.finished_at = utcnow()
                recovered += 1
        if recovered:
            db.commit()
        return recovered

    def submit(
        self,
        db: Session,
        job_type: str,
        payload: dict[str, Any],
        runner: Callable[[JobContext, dict[str, Any]], dict[str, Any]],
        idempotency_key: str | None = None,
        run_inline: bool = False,
    ) -> Job:
        if idempotency_key:
            existing = db.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
            if existing is not None:
                return existing

        job = Job(
            job_id=str(uuid.uuid4()),
            idempotency_key=idempotency_key,
            job_type=job_type,
            status="QUEUED",
            progress=0,
            payload_json=payload,
            created_at=utcnow(),
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        if run_inline:
            self._execute(job.job_id, runner)
            db.expire_all()
            refreshed = db.get(Job, job.job_id)
            assert refreshed is not None
            return refreshed

        self._executor.submit(self._execute, job.job_id, runner)
        return job

    def request_cancel(self, db: Session, job_id: str) -> Job:
        job = db.get(Job, job_id)
        if job is None:
            raise AquilaError("JOB_NOT_FOUND", f"Job '{job_id}' does not exist.", status_code=404)
        if job.status == "QUEUED":
            job.status = "CANCELLED"
            job.finished_at = utcnow()
        elif job.status == "RUNNING":
            job.status = "CANCEL_REQUESTED"
            # Immediately kill any attached child subprocesses (e.g., Qlib / TradingAgents CLI)
            self._terminate_job_subprocesses(job_id)
        db.commit()
        db.refresh(job)
        return job

    def _execute(
        self,
        job_id: str,
        runner: Callable[[JobContext, dict[str, Any]], dict[str, Any]],
    ) -> None:
        worker_id = f"worker-{uuid.uuid4().hex[:8]}"
        factory = get_session_factory()
        with factory() as db:
            job = db.get(Job, job_id)
            if job is None or job.status in ("CANCELLED", "CANCEL_REQUESTED"):
                if job and job.status == "CANCEL_REQUESTED":
                    job.status = "CANCELLED"
                    job.finished_at = utcnow()
                    db.commit()
                return
            job.status = "RUNNING"
            job.worker_id = worker_id
            job.started_at = utcnow()
            job.heartbeat_at = utcnow()
            job.progress = 5
            payload = dict(job.payload_json or {})
            db.commit()

        ctx = JobContext(job_id=job_id, worker_id=worker_id, manager=self)
        try:
            result = runner(ctx, payload) or {}
            with factory() as db:
                job = db.get(Job, job_id)
                if job is None:
                    return
                if job.status == "CANCEL_REQUESTED":
                    job.status = "CANCELLED"
                else:
                    job.status = "SUCCEEDED"
                    job.progress = 100
                    job.result_json = result
                    job.result_uri = result.get("result_uri") or result.get("artifact_uri")
                job.heartbeat_at = utcnow()
                job.finished_at = utcnow()
                db.commit()
        except InterruptedError as cancel_exc:
            self._terminate_job_subprocesses(job_id)
            with factory() as db:
                job = db.get(Job, job_id)
                if job:
                    job.status = "CANCELLED"
                    job.error_code = "JOB_CANCELLED"
                    job.error_message = str(cancel_exc)
                    job.finished_at = utcnow()
                    db.commit()
        except Exception as exc:
            self._terminate_job_subprocesses(job_id)
            tb = traceback.format_exc()
            logger.error("Job %s (%s) failed: %s", job_id, worker_id, exc)
            with factory() as db:
                job = db.get(Job, job_id)
                if job:
                    if job.status == "CANCEL_REQUESTED":
                        job.status = "CANCELLED"
                        job.error_code = "JOB_CANCELLED"
                        job.error_message = "Subprocess terminated upon user cancellation request."
                    else:
                        job.status = "FAILED"
                        job.error_code = getattr(exc, "code", exc.__class__.__name__)
                        job.error_message = str(exc)
                        job.stderr_log = tb[-8000:]
                    job.finished_at = utcnow()
                    db.commit()


job_manager = JobManager(max_workers=3)


def serialize_job(job: Job) -> dict[str, Any]:
    error_obj = None
    if job.error_code or job.error_message:
        error_obj = {
            "code": job.error_code or "JOB_FAILED",
            "message": job.error_message or "Task failed.",
            "stderr_excerpt": (job.stderr_log or "")[-1200:] or None,
        }
    return {
        "job_id": job.job_id,
        "job_type": job.job_type,
        "status": job.status,
        "progress": job.progress,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "result_uri": job.result_uri,
        "result": job.result_json or {},
        "error": error_obj,
    }
