"""
Background jobs. Work is an async function that usually calls a worker service; state lives in
memory for fast polling and is persisted to Postgres (jobs table) on every status change.
Workers report progress via POST /internal/jobs/{id}/progress (contracts.Progress).
"""
from __future__ import annotations

import asyncio
import logging
import time
import traceback
import uuid
from typing import Any, Awaitable, Callable

from studio_core.contracts import Progress
from studio_core.domain import now_iso

from ..infrastructure import llm
from ..infrastructure.repositories import jobs as job_repo, logs
from ..infrastructure.workers import WorkerCallError

log = logging.getLogger("studio.jobs")

LIVE: dict[str, dict] = {}
_last_persist: dict[str, float] = {}


class JobFailed(RuntimeError):
    """Expected failure with a user-facing message."""


class JobContext:
    def __init__(self, job: dict):
        self.job = job
        self.id = job["id"]
        self.project_id = job["project_id"]

    def progress(self, fraction: float | None = None, message: str | None = None) -> None:
        if fraction is not None:
            self.job["progress"] = round(max(0.0, min(1.0, fraction)), 3)
        if message is not None:
            self.job["message"] = message
        _persist_soon(self.job)


def _persist_soon(job: dict) -> None:
    now = time.monotonic()
    if now - _last_persist.get(job["id"], 0) < 1.5:
        return
    _last_persist[job["id"]] = now
    asyncio.get_running_loop().create_task(job_repo.upsert(job))


async def start(kind: str, project_id: str | None, label: str, work: Callable[[JobContext], Awaitable[Any]]) -> dict:
    job = {"id": uuid.uuid4().hex, "kind": kind, "project_id": project_id, "label": label, "status": "running",
           "progress": 0.0, "message": "", "result": None, "error": None, "created_at": now_iso()}
    LIVE[job["id"]] = job
    await job_repo.upsert(job)
    await logs.add("studio-api", "job.started", label, project_id=project_id, job_id=job["id"], data={"kind": kind})

    async def runner():
        ctx = JobContext(job)
        try:
            job["result"] = await work(ctx)
            job["status"], job["progress"] = "done", 1.0
            await logs.add("studio-api", "job.finished", label, project_id=project_id, job_id=job["id"],
                           data={"kind": kind})
        except (JobFailed, WorkerCallError, llm.LLMError, ValueError, LookupError) as e:
            job["status"], job["error"] = "error", str(e)
            await logs.add("studio-api", "job.failed", f"{label}: {e}", project_id=project_id, job_id=job["id"],
                           level="error", data={"kind": kind})
        except Exception as e:  # surface unexpected errors to the UI
            traceback.print_exc()
            job["status"], job["error"] = "error", f"{type(e).__name__}: {e}"
            await logs.add("studio-api", "job.failed", f"{label}: {job['error']}", project_id=project_id,
                           job_id=job["id"], level="error", data={"kind": kind, "trace": traceback.format_exc()[-2000:]})
        job["finished_at"] = now_iso()
        await job_repo.upsert(job)
        asyncio.get_running_loop().call_later(3600, LIVE.pop, job["id"], None)

    asyncio.get_running_loop().create_task(runner())
    return job


async def get(jid: str) -> dict | None:
    return LIVE.get(jid) or await job_repo.get(jid)


async def recent(pid: str) -> list[dict]:
    stored = {j["id"]: j for j in await job_repo.recent(pid)}
    stored.update({j["id"]: j for j in LIVE.values() if j["project_id"] == pid})
    return sorted(stored.values(), key=lambda j: str(j.get("created_at")), reverse=True)


def apply_progress(p: Progress) -> bool:
    job = LIVE.get(p.job_id)
    if not job or job["status"] != "running":
        return False
    JobContext(job).progress(p.progress, p.message)
    return True


async def wait(jid: str, timeout: float = 1800) -> dict:
    """Block until a job finishes (used by agent tools that need a result, e.g. voice-over)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        job = LIVE.get(jid)
        if job and job["status"] != "running":
            return job
        await asyncio.sleep(0.5)
    raise JobFailed(f"job {jid} timed out")
