"""
Generation adapters (fal.ai + OpenAI images) — image, image-to-video / text-to-video,
first/last-frame bridges and music. Files are written straight into the project's assets/ folder
on the shared volume; functions return (relative path, meta).
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any

import httpx

from studio_core import storage as store
from studio_core.domain import ASPECTS
from studio_core.keys import get_key
from studio_core.worker import WorkerError

from .fal_utils import download_to
from .models import IMG_MODELS, VIDEO_MODELS


class GenError(WorkerError):
    pass


def _fal():
    key = get_key("fal")
    if not key:
        raise GenError("fal.ai key missing — set it in the Keys page")
    os.environ["FAL_KEY"] = key
    import fal_client
    return fal_client


def _upload(proj_id: str, rel: str | None) -> str | None:
    if not rel:
        return None
    if rel.startswith("http"):
        return rel
    fc = _fal()
    return fc.upload_file(str(store.abs_path(proj_id, rel)))


def _dest(proj_id: str, stem: str, ext: str) -> tuple[Path, str]:
    folder = store.project_dir(proj_id) / "assets"
    p = store.unique_path(folder, f"{stem}_{int(time.time())}{ext}")
    return p, f"assets/{p.name}"


# ── catalogue (for the UI) ───────────────────────────────────────────────────

OPENAI_IMAGE = {"gpt-image-1": {"label": "OpenAI gpt-image-1", "cost": 0.04, "provider": "openai"}}
MUSIC_MODELS = {
    "elevenlabs-music": {"label": "ElevenLabs Music", "provider": "elevenlabs"},
    "fal-stable-audio": {"label": "Stable Audio (fal.ai)", "provider": "fal", "endpoint": "fal-ai/stable-audio"},
}


def catalogue() -> dict:
    def clean(d: dict) -> dict:
        return {k: v for k, v in d.items() if not callable(v) and k != "duration_type"}
    return {
        "image": {**{k: {**clean(v), "provider": "fal"} for k, v in IMG_MODELS.items()}, **OPENAI_IMAGE},
        "video": {k: {**clean(v), "provider": "fal"} for k, v in VIDEO_MODELS.items()},
        "music": MUSIC_MODELS,
    }


# ── image ────────────────────────────────────────────────────────────────────

def _fal_size(aspect: str) -> str:
    return {"16:9": "landscape_16_9", "9:16": "portrait_16_9", "1:1": "square_hd", "4:5": "portrait_4_3"}.get(aspect, "landscape_16_9")


def generate_image(proj_id: str, prompt: str, model: str, aspect: str, ref_path: str | None = None) -> tuple[str, dict]:
    if model == "gpt-image-1":
        import openai
        key = get_key("openai")
        if not key:
            raise GenError("OpenAI key missing — set it in the Keys page")
        size = {"16:9": "1536x1024", "9:16": "1024x1536"}.get(aspect, "1024x1024")
        resp = openai.OpenAI(api_key=key).images.generate(model="gpt-image-1", prompt=prompt, size=size)
        dest, rel = _dest(proj_id, "img", ".png")
        dest.write_bytes(base64.b64decode(resp.data[0].b64_json))
        return rel, {"provider": "openai", "model": model, "prompt": prompt, "cost_usd": 0.04}

    spec = IMG_MODELS.get(model)
    if not spec:
        raise GenError(f"Unknown image model {model}")
    fc = _fal()
    params = dict(spec.get("params") or {})
    if "aspect_ratio" in params:
        params["aspect_ratio"] = aspect
    if "image_size" in params:
        params["image_size"] = _fal_size(aspect)
    if "size" in params:
        params["size"] = _fal_size(aspect)
    payload: dict[str, Any] = {"prompt": prompt, **params}
    if ref_path and spec.get("supports_ref_image"):
        url = _upload(proj_id, ref_path)
        if url:
            payload[spec["ref_image_param"]] = url
    result = fc.run(spec["endpoint"], arguments=payload)
    url = ((result.get("images") or [{}])[0].get("url")
           or (result.get("image") or {}).get("url") or result.get("url"))
    if not url:
        raise GenError("No image in response")
    dest, rel = _dest(proj_id, "img", ".png")
    download_to(url, dest)
    return rel, {"provider": "fal", "model": model, "endpoint": spec["endpoint"], "prompt": prompt,
                 "cost_usd": spec.get("cost")}


# ── video ────────────────────────────────────────────────────────────────────

def generate_video(proj_id: str, prompt: str, model: str, duration: int, aspect: str,
                   image_path: str | None = None, negative: str = "") -> tuple[str, dict]:
    spec = VIDEO_MODELS.get(model)
    if not spec:
        raise GenError(f"Unknown video model {model}")
    fc = _fal()
    image_url = _upload(proj_id, image_path)
    if spec.get("requires_keyframe") and not image_url:
        raise GenError(f"{model} is image-to-video only — pick a start image")
    if image_url:
        endpoint, mode = spec["endpoint_i2v"], "i2v"
    else:
        endpoint, mode = spec.get("endpoint_t2v"), "t2v"
        if not endpoint:
            raise GenError(f"{model} has no text-to-video endpoint — pick a start image")

    dur = min(duration, spec.get("max_duration", duration))
    if spec.get("valid_durations"):
        dur = min(spec["valid_durations"], key=lambda d: abs(d - dur))
    dval: Any = (str(dur) + spec.get("duration_suffix", "")) if spec["duration_type"] is str else dur

    payload: dict[str, Any] = {"prompt": prompt, "duration": dval}
    if spec.get("extra_args"):
        payload.update(spec["extra_args"])
    if image_url:
        payload[spec["keyframe_param"]] = image_url
    else:
        payload["aspect_ratio"] = aspect
    if negative and spec.get("supports_negative"):
        payload["negative_prompt"] = negative

    result = fc.run(endpoint, arguments=payload)
    url = ((result.get("video") or {}).get("url")
           or ((result.get("videos") or [{}])[0]).get("url") or result.get("url"))
    if not url:
        raise GenError("No video in response")
    dest, rel = _dest(proj_id, "vid", ".mp4")
    download_to(url, dest)
    return rel, {"provider": "fal", "model": model, "endpoint": endpoint, "mode": mode, "prompt": prompt,
                 "cost_usd": round(spec["cost_per_sec"] * dur, 4)}


def generate_bridge(proj_id: str, prompt: str, model: str, duration: float, aspect: str,
                    first_path: str, last_path: str, negative: str = "") -> tuple[str, dict]:
    """Video that starts on one frame and lands on another (first/last-frame conditioning)."""
    spec = VIDEO_MODELS.get(model)
    if not spec:
        raise GenError(f"Unknown video model {model}")
    fc = _fal()
    first, last = _upload(proj_id, first_path), _upload(proj_id, last_path)
    if spec.get("endpoint_firstlast"):              # Veo 3.1: first_frame_url / last_frame_url, "4s|6s|8s"
        endpoint = spec["endpoint_firstlast"]
        dur = min([4, 6, 8], key=lambda d: abs(d - duration))
        payload: dict[str, Any] = {"prompt": prompt, "first_frame_url": first, "last_frame_url": last,
                                   "duration": f"{dur}s", "aspect_ratio": aspect if aspect in ("16:9", "9:16") else "auto"}
    elif spec.get("supports_end_frame"):            # Kling v3 / Wan: start image + end_image_url
        endpoint = spec["endpoint_i2v"]
        dur = max(3, min(round(duration), spec.get("max_duration", 10)))
        if spec.get("valid_durations"):
            dur = min(spec["valid_durations"], key=lambda d: abs(d - dur))
        dval: Any = (str(dur) + spec.get("duration_suffix", "")) if spec["duration_type"] is str else dur
        payload = {"prompt": prompt, "duration": dval, spec["keyframe_param"]: first, "end_image_url": last,
                   **(spec.get("extra_args") or {})}
        if negative and spec.get("supports_negative"):
            payload["negative_prompt"] = negative
    else:
        raise GenError(f"{model} can't land on an end frame — pick Veo 3.1, Kling v3 or Wan 2.2")
    result = fc.run(endpoint, arguments=payload)
    url = ((result.get("video") or {}).get("url")
           or ((result.get("videos") or [{}])[0]).get("url") or result.get("url"))
    if not url:
        raise GenError("No video in response")
    dest, rel = _dest(proj_id, "bridge", ".mp4")
    download_to(url, dest)
    return rel, {"provider": "fal", "model": model, "endpoint": endpoint, "mode": "first-last", "prompt": prompt,
                 "cost_usd": round(spec["cost_per_sec"] * dur, 4)}


# ── music ────────────────────────────────────────────────────────────────────

def generate_music(proj_id: str, prompt: str, model: str, seconds: int) -> tuple[str, dict]:
    seconds = max(5, min(int(seconds), 180))
    if model == "elevenlabs-music":
        key = get_key("elevenlabs")
        if not key:
            raise GenError("ElevenLabs key missing — set it in the Keys page")
        r = httpx.post(
            "https://api.elevenlabs.io/v1/music",
            headers={"xi-api-key": key},
            json={"prompt": prompt, "music_length_ms": seconds * 1000},
            timeout=600,
        )
        if r.status_code >= 400:
            raise GenError(f"ElevenLabs music {r.status_code}: {r.text[:300]}")
        dest, rel = _dest(proj_id, "music", ".mp3")
        dest.write_bytes(r.content)
        return rel, {"provider": "elevenlabs", "model": model, "prompt": prompt}

    spec = MUSIC_MODELS.get(model)
    if not spec:
        raise GenError(f"Unknown music model {model}")
    fc = _fal()
    result = fc.run(spec["endpoint"], arguments={"prompt": prompt, "seconds_total": min(seconds, 47)})
    url = (result.get("audio_file") or {}).get("url") or (result.get("audio") or {}).get("url")
    if not url:
        raise GenError("No audio in response")
    dest, rel = _dest(proj_id, "music", ".wav")
    download_to(url, dest)
    return rel, {"provider": "fal", "model": model, "prompt": prompt}


def aspect_size(aspect: str) -> tuple[int, int]:
    return ASPECTS.get(aspect, ASPECTS["16:9"])
