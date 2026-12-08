"""
HTTP clients for the worker services. Requests/responses are studio_core.contracts models;
studio-api attaches the configured provider keys and its progress callback URL.
"""
from __future__ import annotations

from typing import TypeVar

import httpx
from pydantic import BaseModel

from studio_core import keys
from studio_core.contracts import WorkerRequest

from .. import config

T = TypeVar("T", bound=BaseModel)


class WorkerCallError(RuntimeError):
    pass


class WorkerClient:
    def __init__(self, name: str, base_url: str, timeout: float = 1800):
        self.name, self.base_url, self.timeout = name, base_url.rstrip("/"), timeout

    def _prepare(self, req: BaseModel, job_id: str | None) -> dict:
        if isinstance(req, WorkerRequest):
            req = req.model_copy(update={
                "credentials": req.credentials or keys.all_keys(),
                "job_id": req.job_id or job_id,
                "callback_url": req.callback_url or (f"{config.PUBLIC_URL}/internal/jobs/{job_id}/progress" if job_id else None),
            })
        return req.model_dump(mode="json")

    async def call(self, path: str, req: BaseModel, response_model: type[T], *, job_id: str | None = None) -> T:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(f"{self.base_url}{path}", json=self._prepare(req, job_id))
        except httpx.HTTPError as e:
            raise WorkerCallError(f"{self.name} service unreachable ({self.base_url}): {e}") from e
        if r.status_code >= 400:
            try:
                detail = r.json().get("error") or r.json().get("detail") or r.text
            except Exception:
                detail = r.text
            raise WorkerCallError(f"{self.name}: {str(detail)[:1200]}")
        data = r.json()
        if isinstance(data, list):
            return [response_model.model_validate(x) for x in data]  # type: ignore[return-value]
        return response_model.model_validate(data)

    async def get(self, path: str) -> dict:
        try:
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.get(f"{self.base_url}{path}")
                r.raise_for_status()
                return r.json()
        except httpx.HTTPError as e:
            raise WorkerCallError(f"{self.name} service: {e}") from e

    async def health(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(f"{self.base_url}/health")
                return {"ok": r.status_code == 200, **(r.json() if r.status_code == 200 else {})}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}


media = WorkerClient("media", config.MEDIA_URL)
generation = WorkerClient("generation", config.GENERATION_URL)
voice = WorkerClient("voice", config.VOICE_URL)
motion = WorkerClient("motion", config.MOTION_URL)
agents = WorkerClient("agents", config.AGENTS_URL, timeout=30)

ALL = {"media": media, "generation": generation, "voice": voice, "motion": motion, "agents": agents}
