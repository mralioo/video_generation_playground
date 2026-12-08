"""
Text / vision LLM calls used by the Studio (director, script writer, asset describer).

Two back-ends:
  * Anthropic Claude (default) — official `anthropic` SDK
  * OpenAI (optional alternative) — official `openai` SDK

Both return plain text; callers parse JSON with `extract_json`.
"""
from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path

from studio_core.keys import get_key

LLM_MODELS: dict[str, dict] = {
    "claude-fable-5-2": {"provider": "anthropic", "label": "Claude Fable 5.2 — most capable (director)", "vision": True},
    "claude-opus-5-5": {"provider": "anthropic", "label": "Claude Opus 5.5 — default", "vision": True},
    "claude-sonnet-5-5": {"provider": "anthropic", "label": "Claude Sonnet 5.5 — faster", "vision": True},
    "claude-haiku-5-5": {"provider": "anthropic", "label": "Claude Haiku 5.5 — cheapest", "vision": True},
    "gpt-4.1": {"provider": "openai", "label": "OpenAI GPT-4.1", "vision": True},
}


class LLMError(RuntimeError):
    pass


def image_block(path: Path, max_side: int = 768) -> dict | None:
    """Downscale an image (or poster frame) and return a provider-neutral image block."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
        return {"media_type": "image/jpeg", "data": base64.standard_b64encode(buf.getvalue()).decode()}
    except Exception:
        return None


def complete(model: str, system: str, parts: list, effort: str = "high", max_tokens: int = 32000) -> str:
    """
    parts: list of str (text) or dict {"media_type","data"} (base64 image), in order.
    Blocking — call from a worker thread.
    """
    spec = LLM_MODELS.get(model) or {"provider": "anthropic" if model.startswith("claude") else "openai"}
    if spec["provider"] == "anthropic":
        return _anthropic(model, system, parts, effort, max_tokens)
    return _openai(model, system, parts, max_tokens)


def _anthropic(model: str, system: str, parts: list, effort: str, max_tokens: int) -> str:
    import anthropic

    key = get_key("anthropic")
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()

    content = []
    for p in parts:
        if isinstance(p, str):
            content.append({"type": "text", "text": p})
        elif isinstance(p, dict):
            content.append({"type": "image", "source": {"type": "base64", **p}})

    kwargs: dict = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort},
    )
    # Server-side refusal fallback (routes by refusal category) on models that support it.
    if model in ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5"):
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["fallbacks"] = "default"

    try:
        # Long outputs + potentially minutes-long turns → stream and collect.
        with client.beta.messages.stream(**kwargs) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise LLMError("Anthropic key missing or invalid — set it in Settings → API keys")
    except anthropic.RateLimitError:
        raise LLMError("Anthropic rate limit hit — try again shortly")
    except anthropic.APIStatusError as e:
        raise LLMError(f"Anthropic API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise LLMError("Could not reach the Anthropic API")

    if msg.stop_reason == "refusal":
        cat = getattr(msg.stop_details, "category", None) if msg.stop_details else None
        raise LLMError(f"The model declined this request (category: {cat}). Rephrase the brief and retry.")
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if msg.stop_reason == "max_tokens":
        text += "\n"  # caller's JSON repair may still salvage it
    return text


def _openai(model: str, system: str, parts: list, max_tokens: int) -> str:
    import openai

    key = get_key("openai")
    if not key:
        raise LLMError("OpenAI key missing — set it in Settings → API keys")
    client = openai.OpenAI(api_key=key)
    content = []
    for p in parts:
        if isinstance(p, str):
            content.append({"type": "text", "text": p})
        elif isinstance(p, dict):
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:{p['media_type']};base64,{p['data']}"}})
    resp = client.chat.completions.create(
        model=model,
        max_tokens=min(max_tokens, 16000),
        messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
        response_format={"type": "json_object"},
    )
    return (resp.choices[0].message.content or "").strip()


def extract_json(text: str) -> dict:
    """Parse the first JSON object in a model response (tolerates ``` fences / prose)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass
    raise LLMError("Model did not return valid JSON")
