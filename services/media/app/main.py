"""
media service — every ffmpeg operation (Rendering bounded context).

POST /probe          ProbeRequest         → ProbeResult        dimensions, duration, thumbnail, faces, beats
POST /contact-sheet  ContactSheetRequest  → ContactSheetResult frame grid for vision models
POST /render         RenderRequest        → RenderResult       timeline → mp4
POST /lab/frames     FramesRequest        → FramesResult       Clip Lab filmstrip
POST /lab/still      StillRequest         → MediaResult        full-res frame (png)
POST /lab/apply      LabApplyRequest      → MediaResult        segment edit plan → mp4
"""
from studio_core import storage
from studio_core.contracts import (
    ContactSheetRequest, ContactSheetResult, FramesRequest, FramesResult, LabApplyRequest, MediaResult,
    ProbeRequest, ProbeResult, RenderRequest, RenderResult, StillRequest,
)
from studio_core.domain import timeline_duration
from studio_core.worker import WorkerError, create_worker_app, run_job

from . import lab_ops, look, render

app = create_worker_app("media")


@app.post("/probe", response_model=ProbeResult)
async def probe(req: ProbeRequest):
    def work(_):
        if not storage.abs_path(req.project_id, req.asset.path).exists():
            raise WorkerError(f"file not found: {req.asset.path}")
        asset = storage.make_thumb(req.project_id, req.asset.model_copy(deep=True))
        asset.meta.update(look.learn(storage.abs_path(req.project_id, asset.path), asset.kind))
        return ProbeResult(asset=asset)
    return await run_job(req, work)


@app.post("/contact-sheet", response_model=ContactSheetResult)
async def contact_sheet(req: ContactSheetRequest):
    def work(_):
        if req.asset.kind != "video":
            raise WorkerError("contact sheets are for video assets")
        path, times = storage.contact_sheet(req.project_id, req.asset, max(2, min(req.frames, 16)), req.width)
        return ContactSheetResult(path=path, times=times)
    return await run_job(req, work)


@app.post("/render", response_model=RenderResult)
async def render_timeline(req: RenderRequest):
    def work(progress):
        out = render.render(req.project, req.quality, progress)
        return RenderResult(path=storage.rel_path(req.project_id, out), duration=timeline_duration(req.project),
                            size_bytes=out.stat().st_size)
    return await run_job(req, work)


def _session(req):
    s = req.project.lab_session(req.session_id)
    if not s:
        raise WorkerError("lab session not found")
    return s


@app.post("/lab/frames", response_model=FramesResult)
async def lab_frames(req: FramesRequest):
    def work(progress):
        progress(0.1, "Cutting into frames…")
        return FramesResult(frames=lab_ops.extract_frames(req.project, _session(req), req.mode, req.value,
                                                          req.only_range))
    return await run_job(req, work)


@app.post("/lab/still", response_model=MediaResult)
async def lab_still(req: StillRequest):
    return await run_job(req, lambda _: MediaResult(path=lab_ops.full_frame(req.project, req.asset_id, req.t, req.tag)))


@app.post("/lab/apply", response_model=MediaResult)
async def lab_apply(req: LabApplyRequest):
    def work(progress):
        rel, dur = lab_ops.apply_plan(req.project, _session(req), req.ops, progress)
        return MediaResult(path=rel, duration=dur, meta={"provider": "ffmpeg", "model": "clip-lab"})
    return await run_job(req, work)
