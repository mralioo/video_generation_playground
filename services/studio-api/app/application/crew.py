"""
Crew — bridge to the agents service (Creative Intelligence bounded context).

start_run   checkpoint "before", persist the run, hand WorkflowRunRequest to the agents service
on_event    AgentEvent from the agents service → event_log (+ run status / current step)
on_result   WorkflowRunResult → run row, checkpoint "after"
"""
from __future__ import annotations

from studio_core import keys
from studio_core.contracts import AgentEvent, WorkflowOptions, WorkflowRunRequest, WorkflowRunResult
from studio_core.domain import new_id

from .. import config
from ..infrastructure.repositories import logs, projects, runs
from ..infrastructure.workers import WorkerCallError, agents
from . import history

WORKFLOWS = {
    "understand_context": {"label": "Understand the project", "agents": ["context_analyst"],
                           "desc": "Read the linked project folder → project description, what's done so far, brief"},
    "analyze_assets": {"label": "Analyse source material", "agents": ["asset_analyst"],
                       "desc": "Look at every image / video with its source + notes → analysis, usable moments, rights"},
    "write_script": {"label": "Write the script", "agents": ["scriptwriter", "critic"],
                     "desc": "Scriptwriter drafts, critic reviews, writer revises until approved"},
    "direct_cut": {"label": "Direct the cut", "agents": ["director", "critic"],
                   "desc": "Director builds the timeline from assets + script, critic reviews, director refines"},
    "motion_graphics": {"label": "Design motion graphics", "agents": ["motion_designer", "critic"],
                        "desc": "Motion designer writes HTML animations, previews frames, critic refines, then renders"},
    "full_pipeline": {"label": "Full trailer pipeline", "agents": ["context_analyst", "asset_analyst", "scriptwriter",
                                                                   "director", "motion_designer", "critic"],
                      "desc": "Context → asset analysis → script ⇄ critic → voice-over → cut ⇄ critic → motion → draft render"},
}

ROLE_MODEL_SETTING = {"context_analyst": "assistant_model", "asset_analyst": "assistant_model",
                      "scriptwriter": "assistant_model", "director": "director_model",
                      "motion_designer": "assistant_model", "critic": "critic_model"}


async def start_run(pid: str, workflow: str, instruction: str, options: WorkflowOptions) -> dict:
    if workflow not in WORKFLOWS:
        raise ValueError(f"unknown workflow {workflow}")
    proj = await projects.get(pid)
    models = {role: getattr(proj.settings, field) for role, field in ROLE_MODEL_SETTING.items()}
    models.update(options.models)
    options = options.model_copy(update={"models": models,
                                         "rounds": options.rounds or proj.settings.critic_rounds,
                                         "threshold": options.threshold or proj.settings.critic_threshold})
    rid = new_id("run")
    cp = await history.checkpoint(pid, f"Before · {WORKFLOWS[workflow]['label']}", kind="agent", step=workflow,
                                  run_id=rid)
    run = await runs.create(rid, pid, workflow, instruction, options.model_dump(), cp["id"])
    await logs.add("studio-api", "agent.run.queued", f"{WORKFLOWS[workflow]['label']}", project_id=pid, run_id=rid,
                   data={"workflow": workflow, "models": models})
    req = WorkflowRunRequest(run_id=rid, project_id=pid, workflow=workflow, instruction=instruction, options=options,
                             studio_url=config.PUBLIC_URL, credentials=keys.all_keys())
    try:
        await agents.call("/runs", req, AgentAck)
    except WorkerCallError as e:
        await runs.update(rid, status="failed", error=str(e))
        await logs.add("studio-api", "agent.run.failed", str(e), project_id=pid, run_id=rid, level="error")
        raise
    await runs.update(rid, status="running")
    return await runs.get(rid)


async def on_event(ev: AgentEvent) -> None:
    level = {"error": "error", "warning": "warning", "usage": "debug"}.get(ev.type, "info")
    await logs.add("agents", f"agent.{ev.type}", ev.message, project_id=ev.project_id, run_id=ev.run_id, level=level,
                   data={"agent": ev.agent, "step": ev.step, **ev.data})
    if ev.type == "step_started":
        await runs.update(ev.run_id, current_step=ev.step, status="running")


async def on_result(res: WorkflowRunResult) -> None:
    run = await runs.get(res.run_id)
    await runs.update(res.run_id, status=res.status, result=res.model_dump(), error=res.error, current_step="")
    if res.status == "completed":
        await history.checkpoint(run["project_id"], f"After · {WORKFLOWS.get(run['workflow'], {}).get('label', run['workflow'])}",
                                 kind="agent", step=run["workflow"], run_id=res.run_id)
    await logs.add("agents", "agent.run.finished", res.summary or res.error or res.status, project_id=run["project_id"],
                   run_id=res.run_id, level="error" if res.status == "failed" else "info",
                   data={"status": res.status, "usage": res.usage, "steps": [s.model_dump() for s in res.steps]})


async def cancel(rid: str) -> dict:
    run = await runs.get(rid)
    try:
        await agents.call(f"/runs/{rid}/cancel", CancelBody(), AgentAck)
    except WorkerCallError:
        pass
    if run["status"] in ("queued", "running"):
        await runs.update(rid, status="cancelled")
    return await runs.get(rid)


from pydantic import BaseModel  # noqa: E402


class AgentAck(BaseModel):
    ok: bool = True
    run_id: str | None = None


class CancelBody(BaseModel):
    reason: str = "cancelled from the studio"
