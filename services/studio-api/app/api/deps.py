from fastapi import Header, HTTPException

from studio_core.domain import Project

from .. import config
from ..infrastructure.repositories import NotFound, projects


async def load(pid: str) -> Project:
    try:
        return await projects.get(pid)
    except NotFound:
        raise HTTPException(404, "project not found")


def session_of(proj: Project, sid: str):
    s = proj.lab_session(sid)
    if not s:
        raise HTTPException(404, "lab session not found")
    return s


async def internal_auth(x_internal_token: str | None = Header(default=None)):
    """Service-to-service calls (/internal/*) — require INTERNAL_TOKEN when one is configured."""
    if config.INTERNAL_TOKEN and x_internal_token != config.INTERNAL_TOKEN:
        raise HTTPException(401, "bad internal token")
