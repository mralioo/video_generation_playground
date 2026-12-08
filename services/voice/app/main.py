"""
voice service — text-to-speech (Voice bounded context).

GET  /providers                        provider registry
POST /tts     VoiceRequest     → MediaResult   (wav / mp3 in the project's assets/)
POST /voices  VoiceListRequest → list[Voice]
"""
from studio_core import keys
from studio_core.contracts import MediaResult, Voice, VoiceListRequest, VoiceRequest
from studio_core.worker import create_worker_app, run_job

from . import providers

app = create_worker_app("voice")


@app.get("/providers")
async def list_providers():
    return providers.PROVIDERS


@app.post("/tts", response_model=MediaResult)
async def tts(req: VoiceRequest):
    def work(progress):
        rel, meta = providers.TTS[req.provider](req, progress)
        return MediaResult(path=rel, duration=meta.pop("duration", None), meta=meta)
    return await run_job(req, work)


@app.post("/voices", response_model=list[Voice])
async def list_voices(req: VoiceListRequest):
    with keys.use_credentials(req.credentials):
        return providers.voices(req.provider)
