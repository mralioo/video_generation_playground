"""
Voice-over providers (Voice bounded context).

Gradium (default) — REST  POST {GRADIUM_BASE_URL}/speech/tts   header x-api-key
    body {text, voice_id, output_format: "wav", only_audio: true, json_config?: "{\"padding_bonus\": s}"}
    → raw WAV (48 kHz, 16-bit mono). Long scripts are split at sentence boundaries (the free plan
    caps a session at 1,500 characters) and the WAV chunks are joined.
ElevenLabs, OpenAI TTS — alternatives.
"""
from __future__ import annotations

import io
import json
import os
import re
import time
import wave

import httpx

from studio_core import storage as store
from studio_core.contracts import Voice, VoiceRequest
from studio_core.keys import get_key
from studio_core.worker import WorkerError

GRADIUM_BASE = os.environ.get("GRADIUM_BASE_URL", "https://api.gradium.ai/api").rstrip("/")
GRADIUM_CHUNK = int(os.environ.get("GRADIUM_MAX_CHARS", "1200"))

# Flagship catalogue voices (docs.gradium.ai) — used when the voices endpoint is unreachable.
GRADIUM_FLAGSHIP = [
    ("Bla6SbVMczYnOhfK", "Marlowe", "en-us", "feminine"), ("2rvLkgYrTjtRKncj", "Warren", "en-us", "masculine"),
    ("jtEKaLYNn6iif5PR", "Sydney", "en-us", "feminine"), ("KWJiFWu2O9nMPYcR", "John", "en-us", "masculine"),
    ("So1JQqkLvBzUhTIP", "Lydia", "en-gb", "feminine"), ("A255XGZGUmCRQF3X", "Jasper", "en-gb", "masculine"),
    ("0fvH6XAKvA748v2v", "Tiphaine", "fr-fr", "feminine"), ("F7Iib4MAyHIRed0x", "Armand", "fr-fr", "masculine"),
    ("MxhgvuHuUER7qjmL", "Jule", "de-de", "feminine"), ("SKaMrKh4pNVD5dLg", "Arne", "de-de", "masculine"),
    ("zQ07ICK7Zqh1EGIq", "Sibilia", "es-mx", "feminine"), ("EttFEG1C64bU6J3t", "Lucio", "es-es", "masculine"),
    ("PFqBlOXTW2ah2iBK", "Tainá", "pt-br", "feminine"), ("Qit9Oc9fEO9yXsVw", "Caio", "pt-br", "masculine"),
]

PROVIDERS = {
    "gradium": {"label": "Gradium", "default_voice": "Bla6SbVMczYnOhfK", "model": "default"},
    "elevenlabs": {"label": "ElevenLabs", "default_voice": "JBFqnCBsd6RMkjVDRZzb", "model": "eleven_multilingual_v2"},
    "openai": {"label": "OpenAI TTS", "default_voice": "alloy", "model": "gpt-4o-mini-tts",
               "voices": ["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"]},
}


class VoiceError(WorkerError):
    pass


def _dest(pid: str, ext: str):
    p = store.unique_path(store.project_dir(pid) / "assets", f"vo_{int(time.time())}{ext}")
    return p, f"assets/{p.name}"


def _key(provider: str) -> str:
    k = get_key(provider)
    if not k:
        raise VoiceError(f"{PROVIDERS[provider]['label']} key missing — add it on the Keys page")
    return k


# ── Gradium ──────────────────────────────────────────────────────────────────

def split_text(text: str, limit: int = GRADIUM_CHUNK) -> list[str]:
    """Split at sentence ends (then commas, then spaces) so every chunk is ≤ limit characters."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    chunks, cur = [], ""
    for s in sentences:
        while len(s) > limit:                       # one very long sentence
            cut = max(s.rfind(", ", 0, limit - 1), s.rfind(" ", 0, limit - 1))
            end = cut + 1 if cut > limit // 3 else limit
            piece, s = s[:end].strip(), s[end:].strip()
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(piece)
        if len(cur) + len(s) + 1 > limit:
            chunks.append(cur); cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c]


def _join_wavs(parts: list[bytes]) -> tuple[bytes, float]:
    out = io.BytesIO()
    params, frames = None, 0
    with wave.open(out, "wb") as w:
        for b in parts:
            with wave.open(io.BytesIO(b), "rb") as r:
                if params is None:
                    params = r.getparams()
                    w.setnchannels(params.nchannels); w.setsampwidth(params.sampwidth); w.setframerate(params.framerate)
                elif (r.getnchannels(), r.getsampwidth(), r.getframerate()) != (params.nchannels, params.sampwidth, params.framerate):
                    raise VoiceError("Gradium returned chunks with different audio formats")
                data = r.readframes(r.getnframes())
                frames += r.getnframes()
                w.writeframes(data)
    return out.getvalue(), round(frames / (params.framerate if params else 48000), 3)


def gradium_tts(req: VoiceRequest, progress) -> tuple[str, dict]:
    key = _key("gradium")
    voice = req.voice_id or PROVIDERS["gradium"]["default_voice"]
    chunks = split_text(req.text)
    if not chunks:
        raise VoiceError("nothing to say — text is empty")
    parts = []
    for i, chunk in enumerate(chunks):
        progress(i / len(chunks), f"Gradium · part {i + 1}/{len(chunks)}")
        body: dict = {"text": chunk, "voice_id": voice, "output_format": "wav", "only_audio": True}
        if req.speed:
            body["json_config"] = json.dumps({"padding_bonus": max(-4.0, min(4.0, req.speed))})
        r = httpx.post(f"{GRADIUM_BASE}/speech/tts", headers={"x-api-key": key}, json=body, timeout=300)
        if r.status_code >= 400:
            raise VoiceError(f"Gradium TTS {r.status_code}: {r.text[:300]}")
        if not r.content.startswith(b"RIFF"):
            raise VoiceError(f"Gradium returned {r.headers.get('content-type', '?')} instead of WAV: {r.text[:200]}")
        parts.append(r.content)
    audio, dur = _join_wavs(parts) if len(parts) > 1 else (parts[0], None)
    dest, rel = _dest(req.project_id, ".wav")
    dest.write_bytes(audio)
    return rel, {"provider": "gradium", "model": "default", "voice": voice, "text": req.text, "chunks": len(parts),
                 "duration": dur}


def gradium_voices() -> list[Voice]:
    flagship = [Voice(id=i, name=n, language=l, gender=g, description="Gradium flagship")
                for i, n, l, g in GRADIUM_FLAGSHIP]
    k = get_key("gradium")
    if not k:
        return flagship
    try:
        r = httpx.get(f"{GRADIUM_BASE}/voices/", headers={"x-api-key": k},
                      params={"include_catalog": "true", "limit": 200}, timeout=30)
        r.raise_for_status()
        out = []
        for v in r.json():
            tags = {t.get("category"): t.get("value") for t in v.get("tags") or [] if isinstance(t, dict)}
            out.append(Voice(id=v["uid"], name=v.get("name") or v["uid"], language=v.get("language") or "",
                             gender=tags.get("gender", "") or "", description=v.get("description") or ""))
        return out or flagship
    except Exception:
        return flagship


# ── ElevenLabs / OpenAI ──────────────────────────────────────────────────────

def elevenlabs_tts(req: VoiceRequest, progress) -> tuple[str, dict]:
    key = _key("elevenlabs")
    spec = PROVIDERS["elevenlabs"]
    vid = req.voice_id or spec["default_voice"]
    progress(0.1, "ElevenLabs…")
    r = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}", params={"output_format": "mp3_44100_128"},
                   headers={"xi-api-key": key}, json={"text": req.text, "model_id": spec["model"]}, timeout=180)
    if r.status_code >= 400:
        raise VoiceError(f"ElevenLabs TTS {r.status_code}: {r.text[:300]}")
    dest, rel = _dest(req.project_id, ".mp3")
    dest.write_bytes(r.content)
    return rel, {"provider": "elevenlabs", "model": spec["model"], "voice": vid, "text": req.text}


def openai_tts(req: VoiceRequest, progress) -> tuple[str, dict]:
    import openai
    key = _key("openai")
    spec = PROVIDERS["openai"]
    kwargs: dict = dict(model=spec["model"], voice=req.voice_id or spec["default_voice"], input=req.text)
    if req.direction:
        kwargs["instructions"] = req.direction
    progress(0.1, "OpenAI TTS…")
    resp = openai.OpenAI(api_key=key).audio.speech.create(**kwargs, response_format="mp3")
    dest, rel = _dest(req.project_id, ".mp3")
    dest.write_bytes(resp.content)
    return rel, {"provider": "openai", "model": spec["model"], "voice": kwargs["voice"], "text": req.text}


def elevenlabs_voices() -> list[Voice]:
    k = get_key("elevenlabs")
    if not k:
        return []
    r = httpx.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": k}, timeout=30)
    if r.status_code >= 400:
        return []
    return [Voice(id=v["voice_id"], name=v.get("name", v["voice_id"]),
                  gender=(v.get("labels") or {}).get("gender", ""),
                  description=(v.get("labels") or {}).get("description", "")) for v in r.json().get("voices", [])]


TTS = {"gradium": gradium_tts, "elevenlabs": elevenlabs_tts, "openai": openai_tts}


def voices(provider: str) -> list[Voice]:
    if provider == "gradium":
        return gradium_voices()
    if provider == "elevenlabs":
        return elevenlabs_voices()
    return [Voice(id=v, name=v) for v in PROVIDERS["openai"]["voices"]]
