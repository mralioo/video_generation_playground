"""
Provider credentials.

Resolution order for get_key(provider):
  1. keys attached to the current request (contracts.WorkerRequest.credentials) — set with use_credentials()
  2. an application-registered source (studio-api registers its Postgres-backed key store)
  3. environment variables
"""
from __future__ import annotations

import contextlib
import contextvars
import os
from typing import Callable, Iterator

PROVIDERS: dict[str, dict] = {
    "anthropic": {
        "label": "Anthropic (Claude)",
        "env": ["ANTHROPIC_API_KEY"],
        "used_for": "Agent team brain: context, asset analysis, script, director, motion design, critic",
        "url": "https://platform.claude.com/settings/keys",
    },
    "openai": {
        "label": "OpenAI",
        "env": ["OPENAI_API_KEY", "OPENAI_KEY"],
        "used_for": "Alternative agent brain, gpt-image-1, text-to-speech",
        "url": "https://platform.openai.com/api-keys",
    },
    "gradium": {
        "label": "Gradium",
        "env": ["GRADIUM_API_KEY"],
        "used_for": "Voice-over (default TTS provider)",
        "url": "https://gradium.ai",
    },
    "fal": {
        "label": "fal.ai",
        "env": ["FAL_KEY", "FAL_API_KEY"],
        "used_for": "Image + video generation (FLUX, Kling, Seedance, Veo…), music",
        "url": "https://fal.ai/dashboard/keys",
    },
    "elevenlabs": {
        "label": "ElevenLabs",
        "env": ["ELEVENLABS_API_KEY"],
        "used_for": "Alternative voice-over and music",
        "url": "https://elevenlabs.io/app/settings/api-keys",
    },
}

_request_keys: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar("studio_request_keys", default={})
_source: Callable[[str], str | None] | None = None


def register_source(fn: Callable[[str], str | None]) -> None:
    global _source
    _source = fn


@contextlib.contextmanager
def use_credentials(creds: dict[str, str] | None) -> Iterator[None]:
    token = _request_keys.set({k: v for k, v in (creds or {}).items() if v})
    try:
        yield
    finally:
        _request_keys.reset(token)


def env_key(provider: str) -> str | None:
    for env in PROVIDERS.get(provider, {}).get("env", []):
        if os.environ.get(env):
            return os.environ[env]
    return None


def get_key(provider: str) -> str | None:
    k = _request_keys.get().get(provider)
    if k:
        return k
    if _source:
        k = _source(provider)
        if k:
            return k
    return env_key(provider)


def all_keys() -> dict[str, str]:
    """Every configured key — attached to worker requests by studio-api."""
    return {p: k for p in PROVIDERS if (k := get_key(p))}


def hint(k: str | None) -> str | None:
    return (k[:4] + "…" + k[-4:]) if k and len(k) > 10 else None
