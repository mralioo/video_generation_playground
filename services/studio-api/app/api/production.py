"""Production routes: generation, voice, brain (script / director), motion graphics, Clip Lab, render."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from studio_core import storage
from studio_core.contracts import MotionCreate, MotionSpec
from studio_core.domain import Asset, LabOp, LabSession, Project

from ..application import brain, jobs, production as prod
from ..application.assets import register
from ..domain.rules import sanitize_ops
from ..infrastructure.repositories import projects
from .deps import load, session_of

router = APIRouter(prefix="/api/studio", tags=["production"])


def _dump(assets):
    return {"assets": [a.model_dump() for a in (assets if isinstance(assets, list) else [assets])]}


# ── generation ───────────────────────────────────────────────────────────────

class GenImage(BaseModel):
    prompt: str
    model: str = "nano-banana-2"
    ref_asset_id: str | None = None
    count: int = 1
    apply_style: bool = True
    name: str = ""
    role: str = ""


@router.post("/projects/{pid}/generate/image")
async def gen_image(pid: str, b: GenImage):
    await load(pid)
    return await jobs.start("image", pid, f"Image · {b.prompt[:40]}", lambda job: _wrap(prod.image(
        pid, b.prompt, b.model, b.ref_asset_id, b.count, b.apply_style, b.name, b.role, job)))


class GenVideo(BaseModel):
    prompt: str
    model: str = "kling-fast"
    duration: int = 5
    image_asset_id: str | None = None
    apply_style: bool = True
    name: str = ""
    role: str = "b-roll"


@router.post("/projects/{pid}/generate/video")
async def gen_video(pid: str, b: GenVideo):
    await load(pid)

    async def work(job):
        job.progress(0.02, "Rendering on fal.ai (1–4 min)…")
        return _dump(await prod.video(pid, b.prompt, b.model, b.duration, b.image_asset_id, b.apply_style, b.name,
                                      b.role, job))
    return await jobs.start("video", pid, f"Video · {b.prompt[:40]}", work)


class GenVoice(BaseModel):
    text: str
    provider: str | None = None
    voice: str | None = None
    direction: str = ""
    section_id: str | None = None
    name: str = ""


@router.post("/projects/{pid}/generate/voice")
async def gen_voice(pid: str, b: GenVoice):
    proj = await load(pid)
    section = next((s for s in proj.script.sections if s.id == b.section_id), None)

    async def work(job):
        a = await prod.voiceover(pid, b.text, b.provider, b.voice, b.direction, b.section_id, b.name, job)
        return {**_dump(a), "section_id": b.section_id}
    return await jobs.start("voice", pid, f"Voice · {(section.title if section else b.text[:40])}", work)


class GenMusic(BaseModel):
    prompt: str
    model: str = "elevenlabs-music"
    seconds: int = 60
    name: str = ""


@router.post("/projects/{pid}/generate/music")
async def gen_music(pid: str, b: GenMusic):
    await load(pid)
    return await jobs.start("music", pid, f"Music · {b.prompt[:40]}",
                            lambda job: _wrap(prod.music(pid, b.prompt, b.model, b.seconds, b.name, job)))


async def _wrap(coro):
    return _dump(await coro)


# ── brain: single-shot script + director ─────────────────────────────────────

class Instruction(BaseModel):
    instruction: str = ""


@router.post("/projects/{pid}/script")
async def write_script(pid: str, b: Instruction):
    proj = await load(pid)

    async def work(job):
        job.progress(None, f"{proj.settings.assistant_model} is writing…")
        return await asyncio.to_thread(brain.write_script, proj, b.instruction)
    return await jobs.start("script", pid, "Script writer", work)


@router.post("/projects/{pid}/direct")
async def direct(pid: str, b: Instruction):
    proj = await load(pid)
    if not proj.assets:
        raise HTTPException(400, "Add some assets to the bin first")

    async def work(job):
        job.progress(None, f"{proj.settings.director_model} is cutting the montage (can take a few minutes)…")
        return await asyncio.to_thread(brain.direct_montage, proj, b.instruction)
    return await jobs.start("director", pid, "Director · " + (b.instruction[:40] or "first cut"), work)


# ── motion graphics (direct; the agent crew uses the same use-case) ──────────

class MotionPreviewBody(BaseModel):
    spec: MotionSpec
    times: list[float] = []


@router.post("/projects/{pid}/motion/preview")
async def motion_preview(pid: str, b: MotionPreviewBody):
    await load(pid)
    return (await prod.motion_preview(pid, b.spec, b.times)).model_dump()


@router.post("/projects/{pid}/motion")
async def motion_create(pid: str, b: MotionCreate):
    await load(pid)
    return await jobs.start("motion", pid, f"Motion · {b.name or b.spec.kind}",
                            lambda job: _wrap(prod.motion_create(pid, b, job)))


@router.get("/projects/{pid}/assets/{aid}/motion")
async def motion_source(pid: str, aid: str):
    proj = await load(pid)
    a = proj.asset(aid)
    if not a or not a.meta.get("motion"):
        raise HTTPException(404, "not a motion graphic")
    m = a.meta["motion"]
    html = storage.abs_path(pid, m["html_path"]).read_text(encoding="utf-8")
    return {"kind": m.get("kind", "custom"), "title": m.get("title", ""), "duration": m.get("duration", a.duration),
            "html": html}


# ── render ───────────────────────────────────────────────────────────────────

class RenderBody(BaseModel):
    quality: str = "draft"


@router.post("/projects/{pid}/render")
async def start_render(pid: str, b: RenderBody):
    proj = await load(pid)
    if not proj.timeline.video:
        raise HTTPException(400, "Main track is empty — add clips or ask the director for a cut")
    return await jobs.start("render", pid, f"Render · {b.quality}", lambda job: prod.render(pid, b.quality, job))


@router.delete("/projects/{pid}/renders/{rid}")
async def delete_render(pid: str, rid: str):
    await load(pid)
    proj = await projects.mutate(pid, lambda p: setattr(p, "renders", [r for r in p.renders if r.id != rid]))
    return proj.model_dump()


# ── Clip Lab ─────────────────────────────────────────────────────────────────

class LabOpen(BaseModel):
    asset_id: str


@router.post("/projects/{pid}/lab")
async def lab_open(pid: str, b: LabOpen):
    proj = await load(pid)
    a = proj.asset(b.asset_id)
    if not a or a.kind != "video":
        raise HTTPException(400, "pick a video asset")
    if not any(s.asset_id == a.id for s in proj.lab):
        sess = LabSession(asset_id=a.id, range_out=a.duration)
        proj = await projects.mutate(pid, lambda p: p.lab.append(sess))
    return proj.model_dump()


class FramesBody(BaseModel):
    mode: str = "interval"
    value: float = 1.0
    only_range: bool = False


@router.post("/projects/{pid}/lab/{sid}/frames")
async def lab_frames(pid: str, sid: str, b: FramesBody):
    proj = await load(pid)
    sess = session_of(proj, sid)
    return await jobs.start("lab-frames", pid, f"Frames · {proj.asset(sess.asset_id).name}",
                            lambda job: prod.lab_frames(pid, sid, b.mode, b.value, b.only_range, job))


@router.post("/projects/{pid}/lab/{sid}/annotate")
async def lab_annotate(pid: str, sid: str, b: Instruction):
    proj = await load(pid)
    sess = session_of(proj, sid)

    async def work(job):
        job.progress(None, f"{proj.settings.assistant_model} is reviewing {len(sess.frames)} frames…")
        res = await asyncio.to_thread(brain.annotate, proj, sess, b.instruction)
        by = {x["frame_id"]: x for x in res["frames"]}

        def apply(p: Project):
            s = p.lab_session(sid)
            for f in (s.frames if s else []):
                if f.id in by:
                    f.suggestion, f.action = by[f.id]["suggestion"], by[f.id]["action"]
        await projects.mutate(pid, apply)
        return {"session_id": sid, **res}
    return await jobs.start("lab-annotate", pid, "Annotate frames", work)


@router.post("/projects/{pid}/lab/{sid}/plan")
async def lab_plan(pid: str, sid: str, b: Instruction):
    proj = await load(pid)
    sess = session_of(proj, sid)

    async def work(job):
        job.progress(None, f"{proj.settings.assistant_model} is planning the edit…")
        res = await asyncio.to_thread(brain.plan_edit, proj, sess, b.instruction)

        def apply(p: Project):
            s = p.lab_session(sid)
            if s:
                s.plan = [LabOp(**o) for o in res["plan"]]
                s.plan_summary = res["summary"]
        await projects.mutate(pid, apply)
        return {"session_id": sid, **res}
    return await jobs.start("lab-plan", pid, "Plan edit · " + (b.instruction[:40] or "from notes"), work)


class ApplyBody(BaseModel):
    plan: list[dict] | None = None
    name: str = ""


@router.post("/projects/{pid}/lab/{sid}/apply")
async def lab_apply(pid: str, sid: str, b: ApplyBody):
    proj = await load(pid)
    sess = session_of(proj, sid)
    ops = sanitize_ops(proj, sess, b.plan) if b.plan is not None else sess.plan
    if not ops:
        raise HTTPException(400, "edit plan is empty")

    async def work(job):
        a = await prod.lab_apply(pid, sid, ops, b.name, job)
        return {"session_id": sid, **_dump(a)}
    return await jobs.start("lab-apply", pid, f"Render edit · {proj.asset(sess.asset_id).name}", work)


class RegenBody(BaseModel):
    start: float
    end: float
    prompt: str
    model: str = "kling-fast"
    mode: str = "from_start"
    edit_prompt: str = ""
    image_model: str = "nano-banana-2"
    splice: bool = True


@router.post("/projects/{pid}/lab/{sid}/regenerate")
async def lab_regenerate(pid: str, sid: str, b: RegenBody):
    proj = await load(pid)
    session_of(proj, sid)
    if b.end - b.start < 0.5:
        raise HTTPException(400, "select at least 0.5 s")

    async def work(job):
        made = await prod.lab_regenerate(pid, sid, b.start, b.end, b.prompt, b.model, b.mode, b.edit_prompt,
                                         b.image_model, b.splice, job)
        return {"session_id": sid, **_dump(made)}
    return await jobs.start("lab-regen", pid, f"Regenerate {b.start:.1f}–{b.end:.1f}s", work)


class FrameBody(BaseModel):
    t: float


@router.post("/projects/{pid}/lab/{sid}/frame-to-bin")
async def lab_frame_to_bin(pid: str, sid: str, b: FrameBody):
    proj = await load(pid)
    sess = session_of(proj, sid)
    rel = await prod.still(pid, sess.asset_id, b.t, "still")
    src = proj.asset(sess.asset_id)
    await register(pid, Asset(kind="image", name=f"{src.name} @ {b.t:.2f}s", path=rel, source="upload", role="still",
                              description=f"Still from {src.name} at {b.t:.2f}s"))
    return (await projects.get(pid)).model_dump()
