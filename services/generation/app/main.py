"""
generation service — AI media providers (Generation bounded context).

GET  /catalogue                          image / video / music model registry (for the UI)
POST /image   ImageRequest  → MediaResult
POST /video   VideoRequest  → MediaResult
POST /bridge  BridgeRequest → MediaResult  first/last-frame video between two stills
POST /music   MusicRequest  → MediaResult
"""
from studio_core.contracts import BridgeRequest, ImageRequest, MediaResult, MusicRequest, VideoRequest
from studio_core.worker import create_worker_app, run_job

from . import generators as gen

app = create_worker_app("generation")


@app.get("/catalogue")
async def catalogue():
    return gen.catalogue()


def _result(rel_meta) -> MediaResult:
    rel, meta = rel_meta
    return MediaResult(path=rel, meta=meta)


@app.post("/image", response_model=MediaResult)
async def image(req: ImageRequest):
    return await run_job(req, lambda _: _result(gen.generate_image(req.project_id, req.prompt, req.model, req.aspect,
                                                                   req.ref_path)))


@app.post("/video", response_model=MediaResult)
async def video(req: VideoRequest):
    def work(progress):
        progress(0.05, f"Rendering on {req.model} (1–4 min)…")
        return _result(gen.generate_video(req.project_id, req.prompt, req.model, req.duration, req.aspect,
                                          req.image_path, req.negative))
    return await run_job(req, work)


@app.post("/bridge", response_model=MediaResult)
async def bridge(req: BridgeRequest):
    def work(progress):
        progress(0.05, f"Bridging frames with {req.model} (1–4 min)…")
        return _result(gen.generate_bridge(req.project_id, req.prompt, req.model, req.duration, req.aspect,
                                           req.first_path, req.last_path, req.negative))
    return await run_job(req, work)


@app.post("/music", response_model=MediaResult)
async def music(req: MusicRequest):
    def work(progress):
        progress(0.05, "Composing…")
        return _result(gen.generate_music(req.project_id, req.prompt, req.model, req.seconds))
    return await run_job(req, work)
