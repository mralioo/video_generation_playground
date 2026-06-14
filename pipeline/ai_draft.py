"""
pipeline/ai_draft.py — AI-assisted sequence generation from colleague draft text.

Takes a raw Arabic/mixed scene-beat description from a book collaborator and
returns a structured SequenceDraft (one Sequence + 2–6 Plans) via OpenAI
Structured Outputs, with compliance self-healing (same pattern as prompt_ai.py).

Requires OPENAI_KEY in .env and `openai` >= 1.50 (for .parse()).
"""

from __future__ import annotations

import json
import os
from typing import Literal

from pydantic import BaseModel, Field

from pipeline.assets import assets_to_context_block
from pipeline.compliance import check_compliance
from pipeline.schema import MainPrompt

try:
    from openai import OpenAI
    _OPENAI_IMPORTED = True
except ImportError:
    OpenAI = None  # type: ignore[assignment,misc]
    _OPENAI_IMPORTED = False

OPENAI_AVAILABLE = _OPENAI_IMPORTED and bool(os.getenv("OPENAI_KEY"))
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1")

_VIDEO_MODEL_KEYS = Literal[
    "seedance-v1.5-fast",
    "seedance-v1.5-pro",
    "seedance-v2-ref",
    "seedance-v2-norefs",
    "kling-fast",
    "veo-3.1",
    "wan-v2.2",
    "ltx-video-13b",
]


# ─── Structured-output schemas ────────────────────────────────────────────────

class PlanDraft(BaseModel):
    scene_ar: str = Field(description="Arabic title for this shot")
    plan_prompt: str = Field(
        description=(
            "Cinematic English prompt for this individual shot only. "
            "Do NOT include MAIN visual style, respect rules, or sequence context — "
            "those are prepended automatically. Focus on: subject motion, camera move, audio."
        )
    )
    tier: Literal["A", "B", "C"] = Field(description="A=primary hero, B=extension, C=atmosphere")
    priority: Literal["hero", "normal", "atmosphere"]
    duration: Literal[6, 8, 10] = Field(description="Clip duration in seconds")
    model: _VIDEO_MODEL_KEYS = Field(  # type: ignore[valid-type]
        default="seedance-v1.5-fast",
        description="Video model key. Use seedance-v2-ref for hero scenes requiring style refs.",
    )
    respect_lock: bool = Field(
        description="True if this shot involves any restricted figure (Prophet ﷺ or named companions)"
    )
    asset_ids: list[str] = Field(
        default_factory=list,
        description="asset_ids from the VISUAL ASSET CATALOG — places, costumes, motions relevant to this shot",
    )
    restricted_figures_present: list[str] = Field(
        default_factory=list,
        description="Names of restricted figures present (Prophet ﷺ, Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha)",
    )
    notes: str = Field(default="", description="Director notes or generation caveats")


class SequenceDraft(BaseModel):
    title_ar: str = Field(description="Arabic narrative title for this beat/sequence")
    description: str = Field(
        description=(
            "English narrative summary of this beat — display-only, "
            "NOT part of the video prompt. Explains what story moment this covers."
        )
    )
    primary_prompt: str = Field(
        description=(
            "Short shared English scene-setting context for ALL plans in this sequence. "
            "This IS prepended to every plan_prompt via the cascade. "
            "Keep under 2 sentences. Describe the shared location/atmosphere/era."
        )
    )
    location_asset_id: str = Field(
        description="asset_id of the primary place from the VISUAL ASSET CATALOG (type=place)"
    )
    characters_present: list[str] = Field(
        default_factory=list,
        description="asset_ids of characters appearing in this sequence",
    )
    plans: list[PlanDraft] = Field(
        description="2 to 6 individual shot plans for this sequence beat"
    )


# ─── System prompt ────────────────────────────────────────────────────────────

def _build_system_prompt(main: MainPrompt) -> str:
    return (
        'You are a cinematic video-prompt engineer for "الهجريَّة" (The Hijra) — '
        "a 30-minute Arabic audiobook companion video about Prophet Muhammad's ﷺ "
        "migration from Mecca to Medina. Your task is to transform a raw Arabic "
        "scene-beat description from the book author into a structured sequence "
        "of cinematic video generation prompts.\n\n"
        "[MAIN VISUAL STYLE — applied to every shot automatically]\n"
        f"{main.visual_style} {main.color_palette}\n\n"
        "[RESPECT RULES — HARD CONSTRAINTS — NEVER VIOLATE UNDER ANY FRAMING]\n"
        f"{main.respect_rules}\n"
        "The Prophet ﷺ is ALWAYS the camera — strict first-person POV, "
        "his face/silhouette/figure must NEVER appear in any shot. "
        "Restricted companions (Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha) "
        "are shown ONLY from behind, as shadow, or via hands/clothing — never their faces.\n\n"
        "[AVOID IN ALL SHOTS]\n"
        f"Avoid: {main.negative_essentials}\n\n"
        f"{assets_to_context_block()}\n\n"
        "GENERATION RULES:\n"
        "- Output ONE Sequence covering the provided scene beat with 2–6 Plans (shots).\n"
        "- plan_prompt: English only, cinematic, motion-focused. Do NOT include MAIN "
        "  visual style, respect rules, or sequence context — those are prepended automatically "
        "  by the cascade engine. Focus on: what moves (subject action), how it's framed "
        "  (camera move — one primary, slow/smooth), and ambient audio.\n"
        "- primary_prompt: 1–2 English sentences of shared scene-setting context for ALL "
        "  plans (location era atmosphere). IS prepended to every plan_prompt.\n"
        "- asset_ids: select only from the VISUAL ASSET CATALOG above. Used to inject "
        "  reference images/videos into the generation. Include relevant place + motion + costume ids.\n"
        "- respect_lock=true for ANY shot involving the Prophet ﷺ or named companions.\n"
        "- tier A = important narrative shots, B = extension/reaction shots, C = pure atmosphere.\n"
        "- model: use 'seedance-v2-ref' for hero/tier-A scenes with style refs; "
        "  'seedance-v1.5-fast' for normal/atmosphere shots.\n"
        "Output strictly in the provided JSON schema."
    )


# ─── Generation with compliance self-healing ─────────────────────────────────

def get_client() -> "OpenAI":
    if not OPENAI_AVAILABLE:
        raise RuntimeError(
            "OPENAI_KEY not set (or `openai` package not installed). "
            "Set OPENAI_KEY in .env to enable AI draft generation."
        )
    return OpenAI(api_key=os.environ["OPENAI_KEY"])


def polish_plan_prompt(
    plan_prompt: str,
    respect_lock: bool,
    sequence_primary: str,
    main: MainPrompt,
    max_retries: int = 2,
) -> str:
    """
    Polish a single plan_prompt with compliance self-healing.
    Returns polished text (plain string, no JSON wrapping).
    """
    client = get_client()
    system = (
        _build_system_prompt(main)
        + "\n\nTASK: Polish the provided plan_prompt. Keep it concise, cinematic, "
        "motion-focused. Do NOT include MAIN visual style, respect rules, or sequence "
        "context — those are prepended by the cascade engine. Return ONLY the polished "
        "plan_prompt text, no JSON, no extra commentary.\n"
        f"Sequence context (shared primary_prompt): {sequence_primary}"
    )
    feedback = ""
    result = plan_prompt

    for attempt in range(max_retries + 1):
        completion = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": plan_prompt + feedback},
            ],
        )
        result = (completion.choices[0].message.content or "").strip()
        comp = check_compliance(result, respect_lock)
        if comp.ok:
            return result
        if attempt < max_retries:
            feedback = (
                "\n\nCOMPLIANCE VIOLATIONS — fix and resend ONLY the revised plan_prompt:\n"
                + json.dumps(comp.violations, ensure_ascii=False)
            )

    return result


def generate_sequence_from_draft(
    draft_text: str,
    main: MainPrompt,
    max_retries: int = 2,
) -> SequenceDraft:
    """
    Generate a SequenceDraft from a raw colleague draft text (Arabic or mixed).

    Compliance self-healing: each returned plan_prompt is independently checked
    via pipeline.compliance.check_compliance(). Violations trigger a re-ask with
    the violations appended to the user message (up to max_retries). Plans still
    violating after retries are flagged MANUAL_REVIEW_REQUIRED rather than
    silently shipped.
    """
    client = get_client()
    system = _build_system_prompt(main)
    feedback = ""
    draft: SequenceDraft | None = None

    for attempt in range(max_retries + 1):
        completion = client.chat.completions.parse(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": draft_text + feedback},
            ],
            response_format=SequenceDraft,
        )
        msg = completion.choices[0].message
        if msg.refusal:
            raise RuntimeError(f"OpenAI refused: {msg.refusal}")
        draft = msg.parsed

        violations: list[tuple[int, list[str]]] = []
        for i, plan in enumerate(draft.plans):
            result = check_compliance(plan.plan_prompt, plan.respect_lock)
            if not result.ok:
                violations.append((i, result.violations))

        if not violations:
            return draft

        if attempt < max_retries:
            violation_desc = json.dumps(
                [{"plan_index": i, "violations": v} for i, v in violations],
                ensure_ascii=False,
            )
            feedback = (
                "\n\nCOMPLIANCE VIOLATIONS in your previous output — "
                "revise plan_prompt for these plans and resend the FULL schema:\n"
                + violation_desc
            )

    assert draft is not None
    flagged = {i for i, _ in violations}
    for i, plan in enumerate(draft.plans):
        if i in flagged and "MANUAL_REVIEW_REQUIRED" not in plan.restricted_figures_present:
            plan.restricted_figures_present.append("MANUAL_REVIEW_REQUIRED")
    return draft
