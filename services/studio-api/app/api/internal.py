"""
Internal API — service-to-service only (not proxied by nginx). Bodies are studio_core.contracts models.

Workers:  POST /internal/jobs/{id}/progress                     Progress
Agents:   project digest/context/assets reads, writes of context / analysis / script / timeline,
          motion preview + render, voice-over, render, checkpoints, run events + results.

Agent tool callbacks must finish in < 70 s (OpenWorker limit); long operations (voice, motion render,
timeline render) are called by the agents' workflow code, not from inside a tool.
"""
from __future__ import annotations

import base64
import io

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from studio_core import storage
from studio_core.contracts import (
    AgentEvent, AssetAnalysisUpdate, ContactSheetRequest, ContactSheetResult, ContextUpdate, MotionCreate, MotionSpec,
    Progress, ScriptUpdate, TimelineUpdate, WorkflowRunResult,
)
from studio_core.domain import Project, now_iso

from ..application import context as context_app, crew, history, jobs, production as prod
from ..domain.digest import asset_line, project_digest
from ..domain.rules import sanitize_timeline
from ..infrastructure.repositories import logs, projects
from ..infrastructure.workers import media
from .deps import internal_auth, load

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(internal_auth)])


# ── workers ──────────────────────────────────────────────────────────────────

@router.post("/jobs/{jid}/progress")
async def job_progress(jid: str, p: Progress):
    return {"ok": jobs.apply_progress(p.model_copy(update={"job_id": jid}))}


# ── reads ────────────────────────────────────────────────────────────────────

@router.get("/projects/{pid}")
async def project(pid: str):
    return (await load(pid)).model_dump()


@router.get("/projects/{pid}/digest")
async def digest(pid: str):
    proj = await load(pid)
    return {"project_id": pid, "digest": project_digest(proj)}


@router.get("/projects/{pid}/context/files")
async def ctx_files(pid: str, folder: str | None = None):
    proj = await load(pid)
    try:
        return context_app.list_files(proj.context.folder if folder is None else folder)
    except (LookupError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.get("/projects/{pid}/context/file")
async def ctx_file(pid: str, path: str, offset: int = 0, folder: str | None = None):
    proj = await load(pid)
    try:
        return context_app.read_file(proj.context.folder if folder is None else folder, path, 30000, offset)
    except (LookupError, ValueError) as e:
        raise HTTPException(404, str(e))


def _jpeg_b64(path, max_side: int = 1024) -> str:
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


@router.get("/projects/{pid}/assets/{aid}/view")
async def view_asset(pid: str, aid: str):
    """What an agent 'sees': the image itself, a timestamped contact sheet for video, or text/metadata."""
    proj = await load(pid)
    a = proj.asset(aid)
    if not a:
        raise HTTPException(404, "asset not found")
    out = {"asset_id": aid, "kind": a.kind, "info": asset_line(a), "image": None}
    try:
        if a.kind == "image":
            out["image"] = {"mime": "image/jpeg", "base64": _jpeg_b64(storage.abs_path(pid, a.path))}
        elif a.kind == "video":
            sheet = storage.project_dir(pid) / "thumbs" / f"{a.id}_sheet.jpg"
            if not sheet.exists():
                res = await media.call("/contact-sheet", ContactSheetRequest(project_id=pid, asset=a, frames=9),
                                       ContactSheetResult)
                out["times"] = res.times
            out["image"] = {"mime": "image/jpeg", "base64": _jpeg_b64(sheet, 1280)}
            out["info"] += "\n(contact sheet: 9 evenly spaced frames, timestamp in each corner)"
        elif a.kind == "text":
            out["text"] = (a.text or "")[:12000]
    except Exception as e:
        out["warning"] = f"preview unavailable: {e}"
    return out


# ── writes ───────────────────────────────────────────────────────────────────

@router.post("/projects/{pid}/context")
async def write_context(pid: str, body: ContextUpdate):
    await load(pid)

    def apply(p: Project):
        folder = p.context.folder
        p.context = body.context.model_copy(update={"folder": body.context.folder or folder, "updated_at": now_iso()})
        if body.brief:                       # only fill what the user left empty
            for k, v in body.brief:
                if v and not getattr(p.brief, k) and k not in ("template", "target_duration"):
                    setattr(p.brief, k, v)
    await projects.mutate(pid, apply)
    return {"ok": True}


@router.post("/projects/{pid}/assets/analysis")
async def write_analysis(pid: str, body: AssetAnalysisUpdate):
    proj = await load(pid)
    if not proj.asset(body.asset_id):
        raise HTTPException(404, f"unknown asset {body.asset_id}")

    def apply(p: Project):
        a = p.asset(body.asset_id)
        a.analysis = body.analysis.model_copy(update={"analyzed_at": now_iso()})
        if body.description:
            a.description = body.description
        if body.role and not a.role:
            a.role = body.role
    await projects.mutate(pid, apply)
    return {"ok": True}


@router.post("/projects/{pid}/script")
async def write_script(pid: str, body: ScriptUpdate):
    proj = await load(pid)
    old_voice = {s.id: s.voice_asset_id for s in proj.script.sections}

    def apply(p: Project):
        script = body.script.model_copy(deep=True)
        for s in script.sections:           # keep voice-over links for sections whose text did not change
            if s.id in old_voice and not s.voice_asset_id:
                prev = next((x for x in p.script.sections if x.id == s.id), None)
                if prev and prev.voiceover == s.voiceover:
                    s.voice_asset_id = old_voice[s.id]
        p.script = script
        if body.style:
            p.style = body.style
    await projects.mutate(pid, apply)
    return {"ok": True, "sections": len(body.script.sections)}


@router.post("/projects/{pid}/timeline")
async def write_timeline(pid: str, body: TimelineUpdate):
    proj = await load(pid)
    data = body.timeline.model_dump()
    data["summary"] = body.timeline.director_summary or body.note
    tl, warnings = sanitize_timeline(proj, data)
    await projects.mutate(pid, lambda p: setattr(p, "timeline", tl))
    from studio_core.domain import timeline_duration
    proj.timeline = tl
    return {"ok": True, "warnings": warnings, "duration": timeline_duration(proj), "clips": len(tl.video)}


class MotionPreviewBody(BaseModel):
    spec: MotionSpec
    times: list[float] = []


class LookBody(BaseModel):
    base64: str
    mime: str = "image/jpeg"
    question: str = "Describe this image precisely."
    model: str = ""


@router.post("/projects/{pid}/look")
async def look(pid: str, body: LookBody):
    """One-shot vision call for agents (used when a harness session can't take another native image)."""
    import asyncio
    from ..infrastructure import llm
    proj = await load(pid)
    model = body.model or proj.settings.assistant_model
    parts = [{"media_type": body.mime, "data": body.base64}, body.question]
    try:
        text = await asyncio.to_thread(llm.complete, model, "You are the eyes of a video-editing agent. Be concrete, "
                                       "factual and brief; mention timestamps when the image is a contact sheet.",
                                       parts, "low", 3000)
    except Exception as e:
        raise HTTPException(502, f"vision call failed: {e}")
    return {"text": text.strip(), "model": model}


@router.post("/projects/{pid}/motion/preview")
async def motion_preview(pid: str, body: MotionPreviewBody):
    res = await prod.motion_preview(pid, body.spec, body.times)
    return {"image": {"mime": "image/jpeg", "base64": _jpeg_b64(storage.abs_path(pid, res.sheet), 1600)},
            "console_errors": res.console_errors}


@router.post("/projects/{pid}/motion")
async def motion_create(pid: str, body: MotionCreate):
    a = await prod.motion_create(pid, body)
    return {"asset": a.model_dump()}


class VoiceBody(BaseModel):
    section_ids: list[str] | None = None


@router.post("/projects/{pid}/voice")
async def voice_sections(pid: str, body: VoiceBody):
    made = await prod.voice_sections(pid, body.section_ids)
    return {"assets": [{"id": a.id, "name": a.name, "duration": a.duration, "text": a.meta.get("text", "")}
                       for a in made]}


class RenderBody(BaseModel):
    quality: str = "draft"
    run_id: str | None = None


@router.post("/projects/{pid}/render")
async def render(pid: str, body: RenderBody):
    return await prod.render(pid, body.quality, None, body.run_id)


class CheckpointBody(BaseModel):
    label: str
    step: str = ""
    run_id: str | None = None


@router.post("/projects/{pid}/checkpoints")
async def checkpoint(pid: str, body: CheckpointBody):
    return await history.checkpoint(pid, body.label, kind="agent", step=body.step, run_id=body.run_id)


# ── agent runs ───────────────────────────────────────────────────────────────

@router.post("/runs/{rid}/events")
async def run_event(rid: str, ev: AgentEvent):
    await crew.on_event(ev.model_copy(update={"run_id": rid}))
    return {"ok": True}


@router.post("/runs/{rid}/result")
async def run_result(rid: str, res: WorkflowRunResult):
    await crew.on_result(res.model_copy(update={"run_id": rid}))
    return {"ok": True}


@router.post("/log")
async def service_log(body: dict):
    await logs.add(body.get("source", "service"), body.get("kind", "service.log"), body.get("message", ""),
                   project_id=body.get("project_id"), level=body.get("level", "info"), data=body.get("data") or {})
    return {"ok": True}
