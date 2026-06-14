"""
pipeline/schema.py — Sequence → Plan → Scene JSON model.

Pydantic models for the structured project file (hijra_project.json), per
compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md §F.

The cascade is resolved at generation time (pipeline/cascade.py), not stored
flattened — `PlanPrompt.cascade_resolved` is an optional cache only. A single
edit to `Project.main_prompt` therefore propagates to every plan instantly.

`migrate_csv_to_json.py` builds a `Project` from the legacy
prompts/hijra_prompts.csv; `export_flat_csv()` flattens a `Project` back to
that CSV's columns so generate_keyframes.py / generate_hijra.py /
resolve_export.py keep working unchanged during migration.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class MainPrompt(BaseModel):
    """Global rules injected into every plan's cascade (layer 1)."""

    visual_style: str = (
        "Cinematic historical epic, photorealistic, human-like, "
        "natural movement, dramatic composition, sharp focus, high detail."
    )
    color_palette: str = (
        "Warm and earthy tones: dusty browns, sandy beiges, muted terracotta, "
        "golden desert light."
    )
    negative_essentials: str = (
        "modern objects, electricity, logos, text, watermark, distorted "
        "anatomy, cartoon, anime styles."
    )
    # Verbatim from AGENT_CONTEXT.md "Sensitivity constraints — HARD RULES".
    respect_rules: str = (
        "RESPECT RULES (mandatory): The Prophet Muhammad ﷺ is the camera "
        "— strict first-person POV; his face, silhouette, or recognizable "
        "figure must NEVER appear. The main companions (Abu Bakr, Ali, Umar, "
        "Uthman, Bilal, Khadijah, Aisha) are shown only from behind, as "
        "shadow, or via hands/clothing — never their faces. Persecution "
        "scenes are implied only: raised implement → reaction shot → "
        "cut, no impact shown. Never animate a non-compliant keyframe."
    )
    # Intentionally empty: the doc's "slow-motion only" global directive
    # would require rewriting all 70 plan prompts (a creative-content
    # decision, not a code change) — left as an opt-in field for later.
    global_directives: str = ""


class Character(BaseModel):
    name: str
    restricted: bool
    depiction: str | None = None  # e.g. "from-behind|shadow|hands|clothing"
    role_archetype: str | None = None
    attire: str | None = None
    physical: str | None = None
    reference_assets: list[str] = Field(default_factory=list)


class Transition(BaseModel):
    into_plan_id: str
    cue: str


class PlanPrompt(BaseModel):
    """A single shot — the smallest unit that maps to one fal.ai generation call."""

    id: str
    scene_ar: str = ""
    tier: str = "A"
    priority: str = "normal"
    respect_lock: bool = False
    model: str = "seedance-v1.5-fast"
    duration: int = 8
    image_path: str = ""
    ref_urls: list[str] = Field(default_factory=list)
    plan_prompt: str = ""
    negative_prompt: str = ""
    transition: Transition | None = None
    restricted_figures_present: list[str] = Field(default_factory=list)
    cascade_resolved: str | None = None
    notes: str = ""


class Sequence(BaseModel):
    id: str
    title_ar: str = ""
    # English narrative summary of this beat — display-only, never part of
    # resolve_cascade(). For the shared visual/scene-setting text that IS
    # part of the cascade, see `primary_prompt`.
    description: str = ""
    primary_prompt: str = ""
    location: str = ""
    characters_present: list[str] = Field(default_factory=list)
    plans: list[PlanPrompt] = Field(default_factory=list)

    @property
    def plan_count(self) -> int:
        return len(self.plans)


class Project(BaseModel):
    main_prompt: MainPrompt = Field(default_factory=MainPrompt)
    characters: list[Character] = Field(default_factory=list)
    sequences: list[Sequence] = Field(default_factory=list)

    def all_plans(self) -> list[tuple[Sequence, PlanPrompt]]:
        return [(seq, plan) for seq in self.sequences for plan in seq.plans]

    def find_plan(self, plan_id: str) -> tuple[Sequence, PlanPrompt] | None:
        for seq, plan in self.all_plans():
            if plan.id == plan_id:
                return seq, plan
        return None
