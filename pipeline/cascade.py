"""
pipeline/cascade.py — resolve the Main → Sequence → Plan prompt cascade.

Per compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md
§B, the final prompt sent to a video model is:

    FINAL_PROMPT =
        [MAIN]      global rules: visual style, palette, respect rules, negatives
      + [SEQUENCE]  shared location / characters / story-arc context for this plan
      + [PLAN]      this shot's specific subject + action + camera (+ transition cue)

Resolved at generation time (not stored flattened) so a single edit to
`Project.main_prompt` propagates to every plan instantly. The MAIN block is
always first — a stable, byte-identical prefix maximizes OpenAI prompt-cache
hits when pipeline/prompt_ai.py is used (doc §C).
"""

from __future__ import annotations

from pipeline.schema import MainPrompt, PlanPrompt, Sequence


def _join(*parts: str) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def resolve_main(main: MainPrompt) -> str:
    """Concatenate the MAIN layer's sub-fields into one block."""
    return _join(
        main.visual_style,
        main.color_palette,
        main.global_directives,
        main.respect_rules,
        f"Avoid: {main.negative_essentials}" if main.negative_essentials else "",
    )


def resolve_cascade(plan: PlanPrompt, sequence: Sequence, main: MainPrompt) -> str:
    """
    Concatenate MAIN + SEQUENCE.primary_prompt + PLAN.plan_prompt (+ transition
    cue), in this fixed order. An empty `sequence.primary_prompt` is a no-op,
    so a freshly migrated plan (primary_prompt == "") resolves to
    `resolve_main(main) + plan.plan_prompt` — i.e. today's prompt plus the
    MAIN prefix, with no other content change.
    """
    transition_cue = plan.transition.cue if plan.transition else ""
    return _join(
        resolve_main(main),
        sequence.primary_prompt,
        plan.plan_prompt,
        transition_cue,
    )


def cascade_breakdown(plan: PlanPrompt, sequence: Sequence, main: MainPrompt) -> list[dict]:
    """
    Same inputs as resolve_cascade(), but returned as labeled layers for a
    human-readable UI breakdown instead of one flat string. Does not change
    what's sent to the model — resolve_cascade() remains the source of truth
    for the actual API prompt.

    Each item: {"label": str, "scope": str, "content": str}. Layers with
    empty content are omitted.
    """
    layers = [
        {
            "label": "Visual style & palette",
            "scope": "applies to every plan in the project",
            "content": _join(main.visual_style, main.color_palette),
        },
        {
            "label": "Respect rules",
            "scope": "mandatory, applies to every plan in the project",
            "content": main.respect_rules,
        },
        {
            "label": "Global directive",
            "scope": "applies to every plan in the project",
            "content": main.global_directives,
        },
        {
            "label": "Avoid (negative)",
            "scope": "applies to every plan in the project",
            "content": f"Avoid: {main.negative_essentials}" if main.negative_essentials else "",
        },
        {
            "label": "Sequence context",
            "scope": f"shared by all {sequence.plan_count} plan(s) in sequence {sequence.id}",
            "content": sequence.primary_prompt,
        },
        {
            "label": "This shot",
            "scope": f"unique to plan {plan.id}",
            "content": plan.plan_prompt,
        },
        {
            "label": "Transition",
            "scope": f"cue into plan {plan.transition.into_plan_id}" if plan.transition else "",
            "content": plan.transition.cue if plan.transition else "",
        },
    ]
    return [layer for layer in layers if layer["content"].strip()]
