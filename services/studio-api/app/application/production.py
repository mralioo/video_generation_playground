"""
Production use-cases that span services: generate media, voice-over, motion graphics, Clip Lab, render.
Each returns plain data and is called from a job (UI) or directly (agent tools).
"""
from __future__ import annotations

import base64
import io
import re

from studio_core.contracts import (
    BridgeRequest, FramesRequest, FramesResult, ImageRequest, LabApplyRequest, MediaResult, MotionCreate,
    MotionPreviewRequest, MotionPreviewResult, MotionRenderRequest, MotionRenderResult, MotionSpec, MusicRequest,
    RenderRequest, RenderResult, StillRequest, VideoRequest, VoiceRequest,
)
from studio_core import storage
from studio_core.domain import ASPECTS, Asset, LabOp, Project, Render, VideoClip, video_starts

from ..domain.rules import styled
from ..infrastructure.repositories import logs, products, projects
from ..infrastructure.workers import generation, media, motion, voice
from . import history
from .assets import register
from .jobs import JobContext, JobFailed


# ── generation ───────────────────────────────────────────────────────────────

async def image(pid: str, prompt: str, model: str, ref_asset_id: str | None, count: int, apply_style: bool,
                name: str, role: str, job: JobContext | None = None) -> list[Asset]:
    proj = await projects.get(pid)
    ref = proj.asset(ref_asset_id)
    full = styled(proj, prompt, apply_style)
    made = []
    n = max(1, min(count, 4))
    for i in range(n):
        if job:
            job.progress(i / n, f"Image {i + 1}/{n}")
        res = await generation.call("/image", ImageRequest(project_id=pid, prompt=full, model=model,
                                                           aspect=proj.settings.aspect, ref_path=ref.path if ref else None),
                                    MediaResult, job_id=job.id if job else None)
        nm = name or prompt[:48]
        made.append(await register(pid, Asset(kind="image", name=nm if n == 1 else f"{nm} #{i + 1}", path=res.path,
                                              source="generated", role=role, description=prompt, meta=res.meta)))
    return made


async def video(pid: str, prompt: str, model: str, duration: int, image_asset_id: str | None, apply_style: bool,
                name: str, role: str, job: JobContext | None = None) -> Asset:
    proj = await projects.get(pid)
    img = proj.asset(image_asset_id)
    res = await generation.call("/video", VideoRequest(project_id=pid, prompt=styled(proj, prompt, apply_style),
                                                       model=model, duration=duration, aspect=proj.settings.aspect,
                                                       image_path=img.path if img else None,
                                                       negative=proj.style.negative_prompt),
                                MediaResult, job_id=job.id if job else None)
    return await register(pid, Asset(kind="video", name=name or prompt[:48], path=res.path, source="generated",
                                     role=role, description=prompt, meta=res.meta))


async def music(pid: str, prompt: str, model: str, seconds: int, name: str, job: JobContext | None = None) -> Asset:
    res = await generation.call("/music", MusicRequest(project_id=pid, prompt=prompt, model=model, seconds=seconds),
                                MediaResult, job_id=job.id if job else None)
    return await register(pid, Asset(kind="audio", name=name or f"Music · {prompt[:36]}", path=res.path,
                                     source="generated", role="music", description=prompt, meta=res.meta))


# ── voice ────────────────────────────────────────────────────────────────────

async def voiceover(pid: str, text: str, provider: str | None, voice_id: str | None, direction: str,
                    section_id: str | None, name: str, job: JobContext | None = None) -> Asset:
    proj = await projects.get(pid)
    section = next((s for s in proj.script.sections if s.id == section_id), None)
    req = VoiceRequest(project_id=pid, text=text, provider=provider or proj.settings.voice_provider,
                       voice_id=voice_id if voice_id is not None else proj.settings.voice_id, direction=direction,
                       speed=proj.settings.voice_speed)
    res = await voice.call("/tts", req, MediaResult, job_id=job.id if job else None)
    a = await register(pid, Asset(kind="audio", name=name or (f"VO · {section.title}" if section else f"VO · {text[:32]}"),
                                  path=res.path, source="generated", role="voiceover", description=text[:300],
                                  meta=res.meta))
    if section:
        def link(p: Project):
            for s in p.script.sections:
                if s.id == section.id:
                    s.voice_asset_id = a.id
        await projects.mutate(pid, link)
    return a


async def voice_sections(pid: str, section_ids: list[str] | None, job: JobContext | None = None) -> list[Asset]:
    proj = await projects.get(pid)
    todo = [s for s in proj.script.sections if s.voiceover.strip() and (section_ids is None or s.id in section_ids)]
    out = []
    for i, s in enumerate(todo):
        if job:
            job.progress(i / max(1, len(todo)), f"Voice · {s.title}")
        out.append(await voiceover(pid, s.voiceover, None, None, "", s.id, "", job))
    return out


# ── motion graphics ──────────────────────────────────────────────────────────

_ASSET_REF = re.compile(r"asset:([A-Za-z0-9_./-]+)")


def _embed_assets(proj: Project, html: str) -> str:
    """Replace asset:<asset-id> / asset:<project path> with an embedded JPEG/PNG data URI (videos → poster frame)."""
    cache: dict[str, str] = {}

    def data_uri(ref: str) -> str:
        if ref in cache:
            return cache[ref]
        a = proj.asset(ref) or next((x for x in proj.assets if x.path == ref), None)
        if a:
            rel = a.path if a.kind == "image" else a.thumb
        else:
            rel = ref if ref.startswith(("assets/", "thumbs/")) else None
        uri = ""
        if rel:
            try:
                from PIL import Image
                with Image.open(storage.abs_path(proj.id, rel)) as im:
                    has_alpha = im.mode in ("RGBA", "LA", "P")
                    im = im.convert("RGBA" if has_alpha else "RGB")
                    im.thumbnail((2048, 2048))
                    buf = io.BytesIO()
                    im.save(buf, "PNG" if has_alpha else "JPEG", quality=88)
                uri = f"data:image/{'png' if has_alpha else 'jpeg'};base64," + base64.b64encode(buf.getvalue()).decode()
            except Exception:
                uri = ""
        cache[ref] = uri
        return uri
    return _ASSET_REF.sub(lambda m: data_uri(m.group(1)) or m.group(0), html)


def _fit_spec(proj: Project, spec: MotionSpec) -> MotionSpec:
    w, h = ASPECTS.get(proj.settings.aspect, ASPECTS["16:9"])
    return spec.model_copy(update={"width": w, "height": h, "fps": proj.settings.fps or 30,
                                   "duration": max(0.5, min(spec.duration, 30.0)),
                                   "html": _embed_assets(proj, spec.html)})


async def motion_preview(pid: str, spec: MotionSpec, times: list[float]) -> MotionPreviewResult:
    proj = await projects.get(pid)
    spec = _fit_spec(proj, spec)
    times = [t for t in times if 0 <= t <= spec.duration] or [spec.duration * f for f in (0.15, 0.5, 0.95)]
    return await motion.call("/preview", MotionPreviewRequest(project_id=pid, spec=spec, times=times[:9]),
                             MotionPreviewResult)


async def motion_create(pid: str, body: MotionCreate, job: JobContext | None = None) -> Asset:
    proj = await projects.get(pid)
    source_html = body.spec.html
    spec = _fit_spec(proj, body.spec)
    res = await motion.call("/render", MotionRenderRequest(project_id=pid, spec=spec, name=body.name or spec.kind),
                            MotionRenderResult, job_id=job.id if job else None)
    html_path = storage.unique_path(storage.project_dir(pid) / "assets" / "motion",
                                    storage.safe_name(body.name or spec.kind) + ".html")
    html_path.write_text(source_html, encoding="utf-8")
    a = await register(pid, Asset(
        kind="video", name=body.name or spec.title or spec.kind.replace("_", " ").title(), path=res.path,
        source="motion", role="motion-graphic", description=spec.title,
        meta={"provider": "motion", "model": "html", "motion": {
            "kind": spec.kind, "title": spec.title, "duration": spec.duration,
            "html_path": storage.rel_path(pid, html_path)}}))
    if body.add_to_timeline:
        def place(p: Project):
            clip = VideoClip(asset_id=a.id, duration=round(a.duration or spec.duration, 3), label=a.name,
                             note="motion graphic")
            if body.at is None:
                p.timeline.video.append(clip)
            else:
                starts = video_starts(p.timeline)
                idx = next((i for i, t in enumerate(starts) if t >= body.at), len(starts))
                p.timeline.video.insert(idx, clip)
        await projects.mutate(pid, place)
    return a


# ── Clip Lab (ffmpeg side) ───────────────────────────────────────────────────

async def lab_frames(pid: str, sid: str, mode: str, value: float, only_range: bool, job: JobContext) -> dict:
    proj = await projects.get(pid)
    sess = proj.lab_session(sid)
    if not sess:
        raise JobFailed("lab session not found")
    res = await media.call("/lab/frames", FramesRequest(project_id=pid, project=proj, session_id=sid, mode=mode,
                                                        value=value, only_range=only_range), FramesResult, job_id=job.id)
    frames = res.frames
    old = {round(f.t, 2): f for f in sess.frames}         # keep notes on frames at the same timestamp
    for f in frames:
        o = old.get(round(f.t, 2))
        if o:
            f.note, f.suggestion, f.action = o.note, o.suggestion, o.action

    def apply(p: Project):
        s = p.lab_session(sid)
        if s:
            s.frames = frames
    await projects.mutate(pid, apply)
    return {"session_id": sid, "frames": [f.model_dump() for f in frames]}


async def still(pid: str, asset_id: str, t: float, tag: str) -> str:
    proj = await projects.get(pid)
    return (await media.call("/lab/still", StillRequest(project_id=pid, project=proj, asset_id=asset_id, t=t, tag=tag),
                             MediaResult)).path


async def lab_apply(pid: str, sid: str, ops: list[LabOp], name: str, job: JobContext | None) -> Asset:
    proj = await projects.get(pid)
    sess = proj.lab_session(sid)
    res = await media.call("/lab/apply", LabApplyRequest(project_id=pid, project=proj, session_id=sid, ops=ops),
                           MediaResult, job_id=job.id if job else None)
    src = proj.asset(sess.asset_id)
    a = await register(pid, Asset(kind="video", name=name or f"{src.name} · edit", path=res.path, source="generated",
                                  role=src.role, description=f"Edited from {src.name}: " +
                                  "; ".join(o.note for o in ops if o.note)[:400],
                                  meta={**res.meta, "from_asset": src.id}))

    def link(p: Project):
        s = p.lab_session(sid)
        if s:
            s.results.append(a.id)
    await projects.mutate(pid, link)
    return a


async def lab_regenerate(pid: str, sid: str, start: float, end: float, prompt: str, model: str, mode: str,
                         edit_prompt: str, image_model: str, splice: bool, job: JobContext) -> list[Asset]:
    proj = await projects.get(pid)
    sess = proj.lab_session(sid)
    src = proj.asset(sess.asset_id)
    full = styled(proj, prompt, True)
    job.progress(0.02, "Grabbing frames…")
    first = await still(pid, src.id, start, "frame")
    if edit_prompt.strip():
        job.progress(0.05, "Editing the start frame…")
        first = (await generation.call("/image", ImageRequest(project_id=pid, prompt=edit_prompt, model=image_model,
                                                              aspect=proj.settings.aspect, ref_path=first),
                                       MediaResult)).path
    job.progress(0.1, f"Generating {end - start:.1f}s with {model} (1–4 min)…")
    if mode == "bridge":
        last = await still(pid, src.id, end, "frame")
        res = await generation.call("/bridge", BridgeRequest(project_id=pid, prompt=full, model=model,
                                                             duration=end - start, aspect=proj.settings.aspect,
                                                             first_path=first, last_path=last,
                                                             negative=proj.style.negative_prompt), MediaResult, job_id=job.id)
    else:
        res = await generation.call("/video", VideoRequest(project_id=pid, prompt=full, model=model,
                                                           duration=max(2, round(end - start)), aspect=proj.settings.aspect,
                                                           image_path=first, negative=proj.style.negative_prompt),
                                    MediaResult, job_id=job.id)
    gen = await register(pid, Asset(kind="video", name=f"{src.name} · regen {start:.1f}-{end:.1f}s", path=res.path,
                                    source="generated", role="b-roll", description=prompt,
                                    meta={**res.meta, "from_asset": src.id}))
    made = [gen]
    if splice:
        job.progress(0.9, "Splicing back into the clip…")
        ops = []
        if start > 0.1:
            ops.append(LabOp(start=0, end=start, note="original before"))
        ops.append(LabOp(source_asset_id=gen.id, start=0, end=gen.duration or (end - start), note="regenerated range"))
        if (src.duration or 0) - end > 0.1:
            ops.append(LabOp(start=end, end=src.duration, note="original after"))
        made.append(await lab_apply(pid, sid, ops, f"{src.name} · spliced", None))

    def link(p: Project):
        s = p.lab_session(sid)
        if s and gen.id not in s.results:
            s.results.append(gen.id)
    await projects.mutate(pid, link)
    return made


# ── render → product ─────────────────────────────────────────────────────────

async def render(pid: str, quality: str, job: JobContext | None, run_id: str | None = None) -> dict:
    cp = await history.checkpoint(pid, f"Render · {quality}", kind="render", step="render", run_id=run_id)
    proj = await projects.get(pid)
    res = await media.call("/render", RenderRequest(project_id=pid, project=proj, quality=quality), RenderResult,
                           job_id=job.id if job else None)
    rd = Render(path=res.path, quality=quality, duration=res.duration, size_bytes=res.size_bytes,
                checkpoint_id=cp["id"])
    await projects.mutate(pid, lambda p: p.renders.insert(0, rd))
    product = None
    if quality == "final":
        product = await products.create(pid, f"{proj.name} · final", res.path, quality=quality, duration=res.duration,
                                        size_bytes=res.size_bytes, render_id=rd.id, checkpoint_id=cp["id"])
    await logs.add("studio-api", "render.finished", f"{quality} render {res.duration:.1f}s", project_id=pid,
                   run_id=run_id, data={"render_id": rd.id, "checkpoint_id": cp["id"],
                                        "product_id": product["id"] if product else None})
    return {**rd.model_dump(), "product": product}
