"""
pipeline/compliance.py — deterministic respect-rules gate.

This module is the hard, code-level safety gate described in
compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md §C/D:
the LLM (pipeline/prompt_ai.py) is an assistant, never the gate. Every
generated prompt — whether hand-written in the CSV/JSON or produced by the
OpenAI expansion layer — passes through `check_compliance()` before a video
API call is made.

Two independent checks:
  1. `assert_keyframe_required` — respect_lock=yes scenes MUST have an
     approved keyframe (image-to-video only). Raises ComplianceError.
  2. `check_compliance` — regex/keyword scan for face-implying language
     applied to restricted figures. Returns a result object; callers decide
     whether a violation is fatal (respect_lock) or just a warning.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

# ─── Restricted figures (Track 1, doc §E) ────────────────────────────────────
# The Prophet ﷺ + the seven main companions. Per AGENT_CONTEXT.md "Sensitivity
# constraints — HARD RULES": these may NEVER show a face, silhouette, or
# recognizable figure. The Prophet ﷺ specifically is the camera (first-person
# POV) — he has no figure at all.

RESTRICTED_FIGURES: list[str] = [
    "Prophet",
    "Muhammad",
    "Abu Bakr",
    "Ali",
    "Umar",
    "Uthman",
    "Bilal",
    "Khadijah",
    "Aisha",
]

# Phrases that, near a restricted figure's name, indicate a *symbolic-only*
# depiction (acceptable). If a restricted figure is mentioned WITHOUT one of
# these qualifiers nearby, it's a violation.
_SYMBOLIC_QUALIFIERS_RE = re.compile(
    r"\b(from behind|shadow|silhouette|hands?|clothing|robe|cloak|"
    r"POV|point.of.view|unseen|never (?:visible|shown)|out of frame|"
    r"off.frame|implied|back (?:of|to) (?:the )?camera)\b",
    re.IGNORECASE,
)

# Face-implying language — a hard violation anywhere it appears in a
# respect_lock=yes prompt, regardless of which figure it's near.
FACE_VIOLATION_PATTERNS: list[re.Pattern] = [
    re.compile(r"\bface\b", re.IGNORECASE),
    re.compile(r"\bfaces\b", re.IGNORECASE),
    re.compile(r"\blooks? at (?:the )?camera\b", re.IGNORECASE),
    re.compile(r"\bportrait\b", re.IGNORECASE),
    re.compile(r"\bclose.?up on (?:his|her|their) (?:eyes|face)\b", re.IGNORECASE),
    re.compile(r"\bvisible face\b", re.IGNORECASE),
    re.compile(r"\bfacial expression\b", re.IGNORECASE),
]

# A short window of characters scanned on either side of a restricted-figure
# mention when looking for a symbolic qualifier.
_CONTEXT_WINDOW = 60


class ComplianceResult(BaseModel):
    ok: bool
    violations: list[str] = []


class ComplianceError(Exception):
    """Raised when a hard compliance rule is violated (fatal, not a warning)."""


def _name_positions(prompt: str, name: str) -> list[tuple[int, int]]:
    pattern = r"\b" + re.escape(name) + r"\b"
    return [(m.start(), m.end()) for m in re.finditer(pattern, prompt, re.IGNORECASE)]


def check_compliance(
    prompt: str,
    respect_lock: bool,
    restricted_figures_present: list[str] | None = None,
    exclude_prefix: str = "",
) -> ComplianceResult:
    """
    Deterministic scan of a resolved prompt for respect-rule violations.

    - Any FACE_VIOLATION_PATTERNS match in a respect_lock=yes prompt is a
      violation (the Prophet ﷺ / companions must never show a face).
    - Any restricted figure named in `restricted_figures_present` (or
      auto-detected from `prompt` if not supplied) that appears without a
      nearby symbolic qualifier (from behind / shadow / hands / POV / ...)
      is a violation when respect_lock=yes.

    `exclude_prefix`: if `prompt` starts with this string, it's stripped
    before scanning. Pass `resolve_main(main)` here when checking a resolved
    cascade — the MAIN block *states* the respect rules (e.g. "...never their
    faces...", and lists every companion's name), so scanning it would always
    self-flag. Only the sequence/plan content after MAIN needs checking.
    """
    violations: list[str] = []

    if exclude_prefix and prompt.startswith(exclude_prefix):
        prompt = prompt[len(exclude_prefix):]

    if restricted_figures_present is None:
        restricted_figures_present = [
            fig for fig in RESTRICTED_FIGURES
            if re.search(r"\b" + re.escape(fig) + r"\b", prompt, re.IGNORECASE)
        ]

    if respect_lock:
        for pattern in FACE_VIOLATION_PATTERNS:
            if pattern.search(prompt):
                violations.append(f"face-violation pattern '{pattern.pattern}' found in respect_lock prompt")

        for fig in restricted_figures_present:
            for start, end in _name_positions(prompt, fig):
                window = prompt[max(0, start - _CONTEXT_WINDOW): end + _CONTEXT_WINDOW]
                if not _SYMBOLIC_QUALIFIERS_RE.search(window):
                    violations.append(
                        f"restricted figure '{fig}' mentioned without a symbolic "
                        f"qualifier (from behind/shadow/hands/POV/...) nearby"
                    )

    return ComplianceResult(ok=not violations, violations=violations)


def assert_keyframe_required(respect_lock: bool, keyframe_url_or_path: str | None) -> None:
    """
    respect_lock=yes scenes MUST have an approved keyframe (image-to-video
    only). Raises ComplianceError if missing.
    """
    if respect_lock and not keyframe_url_or_path:
        raise ComplianceError(
            "RESPECT_LOCK: scene requires an approved keyframe (image-to-video). "
            "Generate + review the still first. Refusing text-to-video for this scene."
        )
