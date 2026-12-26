"""Meta: catalogue, enums, provider keys, voices, service health."""
import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from studio_core import keys
from studio_core.contracts import CONTRACTS_VERSION, Voice, VoiceListRequest
from studio_core.domain import (
    ASPECTS, FITS, GRADES, MOTIONS, OVERLAY_ANIMATIONS, OVERLAY_POSITIONS, OVERLAY_STYLES, TRANSITIONS,
)

from ..application.crew import WORKFLOWS
from ..domain.arrange import LOOKS
from ..domain.presets import STYLE_PRESETS, TEMPLATES
from ..infrastructure import llm
from ..infrastructure.repositories import settings
from ..infrastructure.workers import ALL, WorkerCallError, generation, voice

router = APIRouter(prefix="/api/studio", tags=["meta"])

VOICE_PROVIDERS = {"gradium": {"label": "Gradium"}, "elevenlabs": {"label": "ElevenLabs"},
                   "openai": {"label": "OpenAI TTS"}}
_catalogue_cache: dict = {}


def key_status() -> list[dict]:
    stored = settings.cache.get("keys", {}) or {}
    out = []
    for pid, info in keys.PROVIDERS.items():
        k = keys.get_key(pid)
        out.append({"id": pid, **info, "configured": bool(k),
                    "source": "studio" if stored.get(pid) else ("env" if k else None), "hint": keys.hint(k)})
    return out


@router.get("/meta")
async def meta():
    if not _catalogue_cache:
        try:
            _catalogue_cache.update(await generation.get("/catalogue"))
        except WorkerCallError:
            pass
    return {
        "contracts": CONTRACTS_VERSION,
        "providers": key_status(),
        "models": {**(_catalogue_cache or {"image": {}, "video": {}, "music": {}}), "voice": VOICE_PROVIDERS},
        "llm_models": llm.LLM_MODELS,
        "templates": TEMPLATES,
        "style_presets": STYLE_PRESETS,
        "workflows": WORKFLOWS,
        "enums": {"transitions": TRANSITIONS, "motions": MOTIONS, "grades": GRADES,
                  "overlay_styles": OVERLAY_STYLES, "overlay_positions": OVERLAY_POSITIONS,
                  "overlay_animations": OVERLAY_ANIMATIONS, "aspects": list(ASPECTS), "fits": FITS},
        "looks": {k: {"label": v["label"], "about": v["about"], "seconds": v["seconds"]} for k, v in LOOKS.items()},
    }


@router.get("/services")
async def services():
    names = list(ALL)
    res = await asyncio.gather(*(ALL[n].health() for n in names))
    return dict(zip(names, res))


class KeyBody(BaseModel):
    provider: str
    key: str | None = None


@router.post("/keys")
async def set_key(body: KeyBody):
    if body.provider not in keys.PROVIDERS:
        raise HTTPException(400, "unknown provider")
    stored = dict(settings.cache.get("keys", {}) or {})
    if body.key and body.key.strip():
        stored[body.provider] = body.key.strip()
    else:
        stored.pop(body.provider, None)
    await settings.set("keys", stored)
    return key_status()


@router.get("/voices/{provider}")
async def voices(provider: str):
    if provider not in VOICE_PROVIDERS:
        raise HTTPException(400, "unknown voice provider")
    try:
        res = await voice.call("/voices", VoiceListRequest(provider=provider, credentials=keys.all_keys()), Voice)
    except WorkerCallError as e:
        raise HTTPException(502, str(e))
    return [v.model_dump() for v in res]
