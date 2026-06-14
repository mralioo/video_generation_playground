"""
pipeline/prompt_ai.py — OpenAI Structured Outputs prompt-refinement layer.

Per compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md
§C. Disabled by default (OPENAI_KEY empty in .env) — set OPENAI_KEY to enable.

  - expand_sequence(): turns a Sequence's existing plans into refined,
    cascade-ready final_prompts via OpenAI Structured Outputs
    (response_format=<pydantic model>, strict JSON schema).
  - polish_prompt(): single-prompt polish/translate helper.

THE LLM IS NEVER THE COMPLIANCE GATE. expand_sequence() runs every
`final_prompt` through pipeline.compliance.check_compliance() and re-asks
(self-healing, up to 2 retries) on violation; if still violating after
retries, the plan is tagged "MANUAL_REVIEW_REQUIRED" rather than shipped
silently. pipeline.compliance + the keyframe-required gate in
generate_hijra.py remain the deterministic, code-level enforcement
(doc §C point 4 / Recommendation 2).

Requires `openai` (added to requirements.txt) and SDK >= 1.50 for
`client.chat.completions.parse(response_format=<pydantic model>)`.
"""

from __future__ import annotations

import json
import os
from typing import Literal

from pydantic import BaseModel, Field

from pipeline.compliance import check_compliance
from pipeline.schema import MainPrompt, Sequence

try:
    from openai import OpenAI
    _OPENAI_IMPORTED = True
except ImportError:  # pragma: no cover - optional dependency
    OpenAI = None  # type: ignore[assignment]
    _OPENAI_IMPORTED = False

OPENAI_AVAILABLE = _OPENAI_IMPORTED and bool(os.getenv("OPENAI_KEY"))
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-mini")
OPENAI_POLISH_MODEL = os.getenv("OPENAI_POLISH_MODEL", "gpt-4.1-mini")


# ─── Structured-output schemas (doc §C) ──────────────────────────────────────

class Transition(BaseModel):
    into_plan_id: str
    cue: str


class PlanPromptExpansion(BaseModel):
    plan_id: str
    tier: Literal["A", "B", "C"]
    priority: Literal["hero", "normal", "atmosphere"]
    respect_lock: bool
    subject_motion: str          # NO appearance re-description for I2V
    camera: str                  # one primary move
    audio: str
    final_prompt: str            # the cascaded, model-ready English prompt
    transition: Transition | None = None
    restricted_figures_present: list[str] = Field(default_factory=list)


class SequenceExpansion(BaseModel):
    sequence_id: str
    plans: list[PlanPromptExpansion]


# ─── Client + system prompt ──────────────────────────────────────────────────

def get_client() -> "OpenAI":
    if not OPENAI_AVAILABLE:
        raise RuntimeError(
            "OpenAI prompt layer disabled: OPENAI_KEY not set (or `openai` "
            "package not installed). See README.md 'OpenAI prompt layer'."
        )
    return OpenAI(api_key=os.environ["OPENAI_KEY"])


def _system_prompt(main: MainPrompt) -> str:
    """
    Byte-stable system prompt (same text every call) so the MAIN respect
    rules sit in a stable prefix and benefit from OpenAI prompt caching
    (doc §C: "API calls ... automatically benefit from Prompt Caching on
    prompts longer than 1,024 tokens").
    """
    return (
        "You are an expert cinematic video-prompt engineer for Seedance, "
        "Kling and Veo image-to-video generation.\n\n"
        f"{main.respect_rules}\n\n"
        "These rules are HARD CONSTRAINTS. You must NEVER output a "
        "final_prompt that shows the face, silhouette, or recognizable "
        "figure of the Prophet Muhammad صلى الله "
        "عليه وسلم or the named "
        "companions — ever, under any framing.\n\n"
        "Prompt grammar: lead with camera (one primary move, slow/smooth/"
        "stable pacing), then subject motion + audio. For image-to-video, "
        "do NOT re-describe the subject's appearance — the keyframe already "
        "defines it; focus on motion, camera and audio. Name characters/"
        "objects/environments consistently. Output strictly in the provided "
        "JSON schema."
    )


def _sequence_to_user_payload(sequence: Sequence) -> str:
    return json.dumps(
        {
            "sequence_id": sequence.id,
            "title_ar": sequence.title_ar,
            "primary_prompt": sequence.primary_prompt,
            "location": sequence.location,
            "characters_present": sequence.characters_present,
            "plans": [
                {
                    "plan_id": p.id,
                    "tier": p.tier,
                    "priority": p.priority,
                    "respect_lock": p.respect_lock,
                    "current_prompt": p.plan_prompt,
                    "restricted_figures_present": p.restricted_figures_present,
                }
                for p in sequence.plans
            ],
        },
        ensure_ascii=False,
    )


# ─── Expansion (self-healing) ────────────────────────────────────────────────

def expand_sequence(sequence: Sequence, main: MainPrompt, max_retries: int = 2) -> SequenceExpansion:
    """
    Expand/refine every plan in `sequence` via OpenAI Structured Outputs.

    The LLM is treated as an assistant only: every returned `final_prompt`
    is independently re-checked with pipeline.compliance.check_compliance().
    On violation, re-ask once per retry with the violations appended to the
    user message. After `max_retries` failed attempts, offending plans get
    "MANUAL_REVIEW_REQUIRED" appended to restricted_figures_present instead
    of being silently shipped.
    """
    client = get_client()
    system = _system_prompt(main)
    base_user = _sequence_to_user_payload(sequence)
    feedback = ""

    expansion: SequenceExpansion | None = None
    for attempt in range(max_retries + 1):
        completion = client.chat.completions.parse(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": base_user + feedback},
            ],
            response_format=SequenceExpansion,
        )
        message = completion.choices[0].message
        if message.refusal:
            raise RuntimeError(f"OpenAI refused expansion request: {message.refusal}")
        expansion = message.parsed

        violations: list[tuple[str, list[str]]] = []
        for plan in expansion.plans:
            result = check_compliance(
                plan.final_prompt, plan.respect_lock, plan.restricted_figures_present
            )
            if not result.ok:
                violations.append((plan.plan_id, result.violations))

        if not violations:
            return expansion

        if attempt < max_retries:
            feedback = (
                "\n\nCOMPLIANCE VIOLATIONS in your previous output — revise "
                "final_prompt for these plans and resend the FULL schema:\n"
                + json.dumps(violations, ensure_ascii=False)
            )

    # Exhausted retries — flag offending plans for human review rather than
    # raising (the deterministic gate in generate_hijra.py still blocks them).
    assert expansion is not None
    flagged_ids = {pid for pid, _ in violations}
    for plan in expansion.plans:
        if plan.plan_id in flagged_ids and "MANUAL_REVIEW_REQUIRED" not in plan.restricted_figures_present:
            plan.restricted_figures_present.append("MANUAL_REVIEW_REQUIRED")
    return expansion


# ─── Single-prompt polish/translate ──────────────────────────────────────────

def polish_prompt(text: str) -> str:
    """Polish/translate a single human-written prompt to clear, model-ready English."""
    client = get_client()
    completion = client.chat.completions.create(
        model=OPENAI_POLISH_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "Polish and translate this AI-video prompt to clear, "
                    "model-ready English. Preserve all content and intent; "
                    "do not add new subjects, and do not remove respect-rule "
                    "qualifiers (from behind / shadow / hands / POV / "
                    "silhouette)."
                ),
            },
            {"role": "user", "content": text},
        ],
    )
    return (completion.choices[0].message.content or "").strip()
