"""
Scaffolding for worker services (media, generation, voice).

    app = create_worker_app("media")

    @app.post("/render", response_model=RenderResult)
    async def render(req: RenderRequest):
        return await run_job(req, lambda progress: do_render(req, progress))

run_job executes blocking work in a thread with the request's credentials active and gives
it a progress(fraction, message) callback that POSTs contracts.Progress to req.callback_url.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
import traceback
from typing import Any, Callable

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import keys
from .contracts import CONTRACTS_VERSION, Progress, WorkerFailure, WorkerRequest

log = logging.getLogger("studio.worker")


class WorkerError(RuntimeError):
    """Expected failure (bad input, provider error) — reported to the caller as 422."""


def create_worker_app(name: str) -> FastAPI:
    app = FastAPI(title=f"Montage Studio · {name}", version=CONTRACTS_VERSION)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": name, "contracts": CONTRACTS_VERSION}

    @app.exception_handler(WorkerError)
    async def worker_error(_: Request, exc: WorkerError):
        return JSONResponse(status_code=422, content=WorkerFailure(error=str(exc)).model_dump())

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        traceback.print_exc()
        return JSONResponse(status_code=500, content=WorkerFailure(error=f"{type(exc).__name__}: {exc}",
                                                                   kind="internal").model_dump())
    return app


def _reporter(req: WorkerRequest) -> Callable[[float, str], None]:
    last = {"t": 0.0}

    def progress(fraction: float, message: str = "") -> None:
        if not (req.callback_url and req.job_id):
            return
        now = time.monotonic()
        if now - last["t"] < 0.7 and fraction < 1:     # throttle
            return
        last["t"] = now
        try:
            httpx.post(req.callback_url, json=Progress(job_id=req.job_id, progress=round(fraction, 3),
                                                       message=message).model_dump(), timeout=5,
                       headers={"X-Internal-Token": os.environ.get("INTERNAL_TOKEN", "")}).raise_for_status()
        except Exception as e:  # progress is best-effort
            log.warning("progress callback failed: %s", e)
    return progress


async def run_job(req: WorkerRequest, work: Callable[[Callable[[float, str], None]], Any]) -> Any:
    progress = _reporter(req)

    def call():
        with keys.use_credentials(req.credentials):
            return work(progress)
    return await asyncio.to_thread(call)
