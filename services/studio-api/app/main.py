"""
studio-api — Montage Studio core service.

Bounded contexts hosted here: Production (projects, timeline, Clip Lab state), Asset Library (uploads,
intake, analysis), History (checkpoints, event log, products) and the orchestration of the worker
services (media, generation, voice, motion) and the agents service.

    uvicorn app.main:app --port 8000          (from services/studio-api)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from studio_core import keys, storage
from studio_core.contracts import CONTRACTS_VERSION

from . import config
from .api import crew, history, internal, meta, production, projects
from .infrastructure import db
from .infrastructure.repositories import jobs as job_repo, runs, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.init()
    await settings.load()
    keys.register_source(lambda p: (settings.cache.get("keys") or {}).get(p))
    await job_repo.interrupt_stale()
    await runs.interrupt_stale()
    yield
    await db.close()


app = FastAPI(title="Montage Studio API", version=CONTRACTS_VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"],
                   allow_headers=["*"])


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "studio-api", "contracts": CONTRACTS_VERSION}


for r in (meta.router, projects.router, production.router, history.router, crew.router, internal.router):
    app.include_router(r)

storage.PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static/studio", StaticFiles(directory=str(storage.PROJECTS_DIR)), name="media")
if config.FRONTEND_DIR.exists():   # dev convenience; in Docker nginx serves the frontend
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="ui")
