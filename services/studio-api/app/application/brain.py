"""
Brain — single-shot frontier-model tasks run inside studio-api (fast, one call each).
Multi-step work with refinement loops goes to the agents service instead.


  write_script     brief + style + assets  →  script sections + asset shopping list
  direct_montage   brief + script + style + asset bin (with vision)  →  full timeline
  describe_asset   one image / video frame  →  short description + role tag
"""
from __future__ import annotations

import json

from studio_core import storage as store

from ..domain.digest import asset_line, context_text
from ..domain.rules import sanitize_ops, sanitize_timeline
from ..infrastructure import llm
from studio_core.domain import (
    GRADES, MOTIONS, OVERLAY_ANIMATIONS, OVERLAY_POSITIONS, OVERLAY_STYLES, TRANSITIONS,
    LabSession, Project, Script, ScriptSection, Timeline,
)

MAX_VISION_ASSETS = 24


def _brief_text(p: Project) -> str:
    b = p.brief
    rows = [
        ("Template", b.template), ("Product / project", b.product), ("Problem", b.problem),
        ("Solution", b.solution), ("Audience", b.audience), ("Key points", b.key_points),
        ("Call to action", b.call_to_action), ("Target duration (s)", b.target_duration), ("Extra notes", b.extra),
    ]
    ctx = context_text(p)
    return "\n".join(f"- {k}: {v}" for k, v in rows if v) + (f"\n\n{ctx}" if ctx else "")


def _style_text(p: Project) -> str:
    s = p.style
    return "\n".join([
        f"- Preset: {s.preset}", f"- Mood: {s.mood}", f"- Palette: {', '.join(s.palette)}",
        f"- Default grade: {s.grade}", f"- Motion language: {s.motion_language}", f"- Pacing: {s.pacing}",
        f"- Visual prompt suffix: {s.visual_prompt}" if s.visual_prompt else "",
        f"- Notes: {s.notes}" if s.notes else "",
    ]).strip()


def _script_text(p: Project) -> str:
    if not p.script.sections:
        return "(no script yet)"
    out = [f"Title: {p.script.title}", f"Logline: {p.script.logline}"]
    for i, s in enumerate(p.script.sections, 1):
        out.append(
            f"{i}. [{s.id}] {s.title} (~{s.duration}s)\n   VO: {s.voiceover}\n   On-screen: {s.on_screen_text}\n"
            f"   Visual: {s.visual}" + (f"\n   Voice asset: {s.voice_asset_id}" if s.voice_asset_id else "")
        )
    return "\n".join(out)


def _asset_parts(p: Project, with_vision: bool) -> list:
    parts: list = []
    n_vision = 0
    for a in p.assets:
        parts.append(asset_line(a))
        if with_vision and a.kind in ("image", "video") and a.thumb and n_vision < MAX_VISION_ASSETS:
            blk = llm.image_block(store.abs_path(p.id, a.thumb))
            if blk:
                parts.append(f"(preview of {a.id})")
                parts.append(blk)
                n_vision += 1
    return parts or ["(asset bin is empty)"]


# ── script writer ────────────────────────────────────────────────────────────

SCRIPT_SYSTEM = """You are a creative director and scriptwriter for short videos: trailers, teasers,
pitches, product demos and explainers. You write tight, spoken-word voice-over (or trailer-style
title cards when the brief calls for them) that sounds
natural when read aloud, and you plan visuals that can be produced with AI image/video generators
or with the user's own screenshots and clips.

Reply with a single JSON object and nothing else."""

SCRIPT_SCHEMA = """{
  "title": "string",
  "logline": "one sentence",
  "sections": [
    {"title": "section title (follow the template sections in the brief)",
     "voiceover": "what the narrator says (≈2.5 words per second of duration)",
     "on_screen_text": "short kinetic title for this beat (≤8 words) or empty",
     "visual": "what we see — reference existing asset ids like as_xxxx when one fits",
     "duration": seconds}
  ],
  "asset_requests": [
    {"kind": "image|video|music", "prompt": "generation prompt, concrete and visual, in the project style",
     "purpose": "which section / why", "duration": seconds (video/music only)}
  ],
  "style": {"mood": "...", "motion_language": "...", "visual_prompt": "short style suffix for all generations",
            "palette": ["#hex", "..."]}
}"""


def write_script(p: Project, instruction: str = "") -> dict:
    parts = [
        "Write the script for this video.\n\nBRIEF\n" + _brief_text(p),
        "\nSTYLE KIT\n" + _style_text(p),
        "\nEXISTING SCRIPT (revise it if present)\n" + _script_text(p),
        "\nASSET BIN — prefer using these before requesting new generations:",
        *_asset_parts(p, with_vision=True),
        f"\nUSER INSTRUCTION: {instruction}" if instruction else "",
        "\nSection durations should add up to roughly the target duration. Request only the "
        "generated assets that are genuinely missing (usually 3–8). Output JSON matching:\n" + SCRIPT_SCHEMA,
    ]
    raw = llm.complete(p.settings.assistant_model, SCRIPT_SYSTEM, [x for x in parts if x],
                       effort="medium", max_tokens=16000)
    data = llm.extract_json(raw)
    sections = []
    for s in data.get("sections", []):
        try:
            sections.append(ScriptSection(
                title=str(s.get("title", "")), voiceover=str(s.get("voiceover", "")),
                on_screen_text=str(s.get("on_screen_text", "")), visual=str(s.get("visual", "")),
                duration=float(s.get("duration", 8) or 8),
            ).model_dump())
        except Exception:
            continue
    return {
        "script": Script(title=data.get("title", ""), logline=data.get("logline", ""), sections=sections,
                         asset_requests=[r for r in data.get("asset_requests", []) if isinstance(r, dict)]).model_dump(),
        "style": data.get("style") or {},
    }


# ── montage director ─────────────────────────────────────────────────────────

DIRECTOR_SYSTEM = """You are an award-winning video editor and motion designer. Given a creative brief,
a script, a style kit and a bin of media assets (you can see previews of the images and video poster frames),
you cut a complete, polished montage as an edit decision list.

Editing principles you care about: a strong hook in the first 3 seconds; cuts motivated by the
voice-over; variety of shot scale and motion; text on screen that reinforces (not repeats) the VO;
breathing room before the call to action; music bed under everything, ducked under narration.

Reply with a single JSON object and nothing else."""


def _director_schema(p: Project) -> str:
    return f"""{{
  "summary": "2–4 sentences: the editorial idea and structure of your cut",
  "video": [   // MAIN TRACK — plays back-to-back in order; a transition overlaps the previous clip
    {{"asset_id": "as_… (image or video) or null for a solid colour card",
      "color": "#hex (only for colour cards)",
      "duration": seconds,
      "trim_in": seconds into a video asset to start from (0 for images),
      "motion": one of {MOTIONS}  (camera move for stills; usually "none" for video),
      "motion_amount": 0.4 (very calm) … 1 (usual) … 1.5 (strong),
      "fit": "auto" (whole on a blurred ground when filling the frame would cut off much) | "fill" | "whole",
      "grade": one of {GRADES} or null for project default,
      "transition": {{"type": one of {TRANSITIONS}, "duration": seconds (0 for cut)}},
      "label": "short name", "note": "why this shot here"}}
  ],
  "overlays": [   // absolute times on the final timeline
    {{"type": "text" | "image", "start": s, "duration": s,
      "text": "…", "asset_id": "as_… for image overlays like logos",
      "style": one of {OVERLAY_STYLES},
      "position": one of {OVERLAY_POSITIONS},
      "animation": one of {OVERLAY_ANIMATIONS},
      "color": "#hex or null", "scale": 1.0, "note": "…"}}
  ],
  "voice": [ {{"asset_id": "as_… (audio)", "start": s, "volume": 1.0, "note": "…"}} ],
  "music": [ {{"asset_id": "as_… (audio)", "start": 0, "duration": s or null, "volume": 0.35,
              "fade_in": s, "fade_out": s, "duck": true, "note": "…"}} ]
}}
Canvas: {p.settings.aspect}. Use only asset ids that exist in the bin. Voice clips must not overlap.
Time the main track so the visuals cover every voice clip, and finish on the call to action."""


def direct_montage(p: Project, instruction: str = "") -> dict:
    current = ""
    if p.timeline.video:
        current = "\nCURRENT CUT (revise it according to the instruction, keep what works):\n" + json.dumps(
            p.timeline.model_dump(exclude={"director_summary"}), ensure_ascii=False)[:20000]
    parts = [
        "BRIEF\n" + _brief_text(p),
        "\nSTYLE KIT\n" + _style_text(p),
        "\nSCRIPT\n" + _script_text(p),
        "\nASSET BIN",
        *_asset_parts(p, with_vision=True),
        current,
        f"\nDIRECTOR INSTRUCTION FROM THE USER: {instruction}" if instruction else "",
        "\nCut the montage. Output JSON matching:\n" + _director_schema(p),
    ]
    raw = llm.complete(p.settings.director_model, DIRECTOR_SYSTEM, [x for x in parts if x],
                       effort=p.settings.director_effort, max_tokens=64000)
    data = llm.extract_json(raw)
    tl, warnings = sanitize_timeline(p, data)
    return {"timeline": tl.model_dump(), "warnings": warnings}


# ── asset describer ──────────────────────────────────────────────────────────

def describe_asset(p: Project, asset_id: str) -> dict:
    a = p.asset(asset_id)
    if not a:
        raise llm.LLMError("asset not found")
    parts: list = [f"Asset name: {a.name} (kind {a.kind}). Project: {p.brief.product or p.name}."]
    if a.thumb and a.kind in ("image", "video"):
        blk = llm.image_block(store.abs_path(p.id, a.thumb), max_side=1024)
        if blk:
            parts.append(blk)
    elif a.kind == "text" and a.text:
        parts.append(a.text[:4000])
    parts.append('Describe this asset for a video editor in one or two sentences (subject, composition, '
                 'mood, any visible text) and suggest a role tag. JSON: {"description": "...", '
                 '"role": "logo|screenshot|ui-demo|b-roll|portrait|team|diagram|product|background|style-ref|other"}')
    raw = llm.complete(p.settings.assistant_model,
                       "You catalogue media for video editors. Reply with JSON only.", parts,
                       effort="low", max_tokens=2000)
    data = llm.extract_json(raw)
    return {"description": str(data.get("description", ""))[:600], "role": str(data.get("role", ""))[:40]}


# ── Clip Lab: annotate + plan ────────────────────────────────────────────────

def _frame_parts(proj: Project, sess: LabSession, limit: int = 40, notes_only: bool = False) -> list:
    parts: list = []
    frames = [f for f in sess.frames if f.note] if notes_only else sess.frames
    step = max(1, len(frames) // limit + (1 if len(frames) % limit else 0)) if len(frames) > limit else 1
    for f in frames[::step]:
        label = f"[{f.id}] t={f.t:.2f}s"
        if f.note:
            label += f" — USER NOTE: {f.note}"
        if f.suggestion:
            label += f" — earlier AI suggestion: {f.suggestion}"
        parts.append(label)
        blk = llm.image_block(store.abs_path(proj.id, f.thumb), max_side=512)
        if blk:
            parts.append(blk)
    return parts


def _context(proj: Project, sess: LabSession) -> str:
    a = proj.asset(sess.asset_id)
    rng = f"{sess.range_in:.2f}s → {(sess.range_out or a.duration or 0):.2f}s"
    return (f"Video: \"{a.name}\" ({a.duration or 0:.2f}s, {a.width}x{a.height}). {a.description}\n"
            f"Selected range: {rng}\nProject: {proj.brief.product or proj.name} — style: {proj.style.mood}; "
            f"{proj.style.motion_language}. Output canvas {proj.settings.aspect}.")


ANNOTATE_SYSTEM = """You are a senior video editor reviewing footage frame by frame (e.g. a screen recording,
demo or b-roll for a presentation video). For each frame decide what the editor should do there.
Reply with a single JSON object only."""


def annotate(proj: Project, sess: LabSession, instruction: str = "") -> dict:
    if not sess.frames:
        raise llm.LLMError("Cut the video into frames first")
    parts = [_context(proj, sess), *_frame_parts(proj, sess),
             f"Editor's goal: {instruction}" if instruction else "",
             'For every frame return {"frame_id","action","suggestion"} where action is one of '
             'keep|cut|slow|speed|zoom|title|replace|grade and suggestion is one short imperative sentence '
             '(what to do and why; for "title" give the title text; for "replace" describe what to generate). '
             'JSON: {"summary": "...", "frames": [ ... ]}']
    raw = llm.complete(proj.settings.assistant_model, ANNOTATE_SYSTEM, [p for p in parts if p],
                       effort="medium", max_tokens=16000)
    data = llm.extract_json(raw)
    ids = {f.id for f in sess.frames}
    out = [{"frame_id": x.get("frame_id"), "action": str(x.get("action", ""))[:20],
            "suggestion": str(x.get("suggestion", ""))[:300]}
           for x in data.get("frames", []) if isinstance(x, dict) and x.get("frame_id") in ids]
    return {"summary": str(data.get("summary", ""))[:1000], "frames": out}


PLAN_SYSTEM = """You are a video editor turning review notes into a precise edit of one clip.
The edit is a list of output segments taken from the source and played in order; anything not listed is cut.
Reply with a single JSON object only."""


def plan_edit(proj: Project, sess: LabSession, instruction: str) -> dict:
    a = proj.asset(sess.asset_id)
    dur = a.duration or 0
    noted = [f for f in sess.frames if f.note or f.suggestion]
    parts = [
        _context(proj, sess),
        "FRAME NOTES (time-ordered):",
        *(_frame_parts(proj, sess, limit=30) if sess.frames else ["(no frames extracted)"]),
        f"\nINSTRUCTION (applies to the selected range unless it says otherwise): {instruction or '(follow the notes)'}",
        f"""\nReturn JSON:
{{"summary": "what the edit does",
  "segments": [{{"start": s, "end": s,           // source times, 0 ≤ start < end ≤ {dur:.2f}
                "speed": 1.0,                    // 0.25–4 (0.5 = slow-motion, 2 = fast)
                "reverse": false, "freeze": 0,   // freeze = hold last frame N seconds
                "motion": one of {MOTIONS},
                "grade": one of {GRADES} or null,
                "text": "" , "text_style": one of {OVERLAY_STYLES}, "text_position": one of {OVERLAY_POSITIONS},
                "mute": false, "note": "why"}}]}}
Keep everything outside the selected range unchanged unless notes say to cut it.
{len(noted)} frames carry notes.""",
    ]
    raw = llm.complete(proj.settings.assistant_model, PLAN_SYSTEM, parts, effort="high", max_tokens=16000)
    data = llm.extract_json(raw)
    ops = sanitize_ops(proj, sess, data.get("segments", []))
    return {"summary": str(data.get("summary", ""))[:1000], "plan": [o.model_dump() for o in ops]}


