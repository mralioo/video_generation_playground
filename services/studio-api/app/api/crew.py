"""Agent crew routes: start / follow / cancel multi-agent workflow runs."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from studio_core.contracts import WorkflowOptions

from ..application import crew
from ..infrastructure.repositories import NotFound, logs, runs
from ..infrastructure.workers import WorkerCallError
from .deps import load

router = APIRouter(prefix="/api/studio", tags=["agents"])


@router.get("/workflows")
async def workflows():
    return crew.WORKFLOWS


class RunBody(BaseModel):
    workflow: str
    instruction: str = ""
    options: WorkflowOptions = WorkflowOptions()


@router.post("/projects/{pid}/agents/runs")
async def start_run(pid: str, b: RunBody):
    await load(pid)
    try:
        return await crew.start_run(pid, b.workflow, b.instruction, b.options)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except WorkerCallError as e:
        raise HTTPException(502, str(e))


@router.get("/projects/{pid}/agents/runs")
async def list_runs(pid: str):
    return await runs.list(pid)


@router.get("/agents/runs/{rid}")
async def get_run(rid: str, after: int = 0):
    try:
        run = await runs.get(rid)
    except NotFound:
        raise HTTPException(404, "run not found")
    return {**run, "events": await logs.list(run_id=rid, after=after, limit=1000)}


@router.post("/agents/runs/{rid}/cancel")
async def cancel_run(rid: str):
    try:
        return await crew.cancel(rid)
    except NotFound:
        raise HTTPException(404, "run not found")
