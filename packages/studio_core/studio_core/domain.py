"""
Montage Studio — domain model (the "published language" shared by every service).

The Project aggregate is persisted by studio-api in Postgres (projects.doc JSONB).
Its media lives on the shared volume under DATA_DIR/projects/<id>/:

    assets/           uploaded, imported, generated and motion-graphic media
    thumbs/           thumbnails, poster frames, contact sheets, Clip Lab frames
    renders/          ffmpeg renders (mp4)

The timeline is deliberately simple so a frontier model can write it directly:

    video     magnetic main track — clips play back-to-back; a clip's
              `transition` overlaps it with the previous clip by its duration
    overlays  absolutely-positioned titles, captions, lower-thirds, logos
    voice     absolutely-positioned voice-over clips
    music     absolutely-positioned music beds (auto-ducked under voice)
"""
from __future__ import annotations

import time
import uuid
from typing import Literal

from pydantic import BaseModel, Field


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


AssetKind = Literal["image", "video", "audio", "text"]
AssetSource = Literal["upload", "intake", "generated", "motion"]

ASPECTS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}

TRANSITIONS = [
    "cut", "fade", "dissolve", "lightfade", "blur", "lightleak", "fadeblack", "fadewhite", "zoomin", "zoomout",
    "pushleft", "pushright", "pushup", "pushdown", "whipleft", "whipright",
    "slideleft", "slideright", "slideup", "slidedown", "wipeleft", "wiperight", "wipeup", "wipedown",
    "smoothleft", "smoothright", "diagonal", "circleopen", "circleclose", "radial", "pixelize",
]
MOTIONS = [
    "none", "zoom_in", "zoom_out", "zoom_in_left", "zoom_in_right", "zoom_out_left", "zoom_out_right",
    "pan_left", "pan_right", "pan_up", "pan_down", "drift_left", "drift_right", "drift_up", "drift_down",
]
FITS = ["fill", "auto", "whole"]           # fill the frame · whole when filling would cut off much · always whole
GRADES = ["none", "warm", "cool", "mono", "cinematic", "vivid", "fade", "noir"]
OVERLAY_STYLES = ["title", "subtitle", "kicker", "lower_third", "caption", "stat", "cta", "quote"]
OVERLAY_POSITIONS = [
    "center", "top", "bottom", "upper_third", "lower_third",
    "top_left", "top_right", "bottom_left", "bottom_right",
]
OVERLAY_ANIMATIONS = ["none", "fade", "rise", "pop", "slide_left", "typewriter"]


# ── assets ───────────────────────────────────────────────────────────────────

class UsableRange(BaseModel):
    start: float = 0.0
    end: float = 0.0
    why: str = ""


class AssetAnalysis(BaseModel):
    """Written by the asset-analyst agent after looking at the media + its source/notes."""
    summary: str = ""                      # what it shows, in one or two sentences
    subjects: list[str] = Field(default_factory=list)
    mood: str = ""
    shot_type: str = ""                    # wide / close-up / screen recording / logo / portrait …
    quality: int = 3                       # 1 (unusable) … 5 (hero shot)
    issues: list[str] = Field(default_factory=list)       # watermark, blur, shaky, low-res, text-heavy …
    usable_ranges: list[UsableRange] = Field(default_factory=list)   # video only
    suggested_uses: list[str] = Field(default_factory=list)          # "opening hook", "end card bg" …
    rights_note: str = ""                  # licence / attribution derived from the source
    tags: list[str] = Field(default_factory=list)
    analyzed_by: str = ""                  # model id
    analyzed_at: str = ""


class Asset(BaseModel):
    id: str = Field(default_factory=lambda: new_id("as"))
    kind: AssetKind
    name: str
    path: str                              # relative to project dir, e.g. assets/foo.png
    thumb: str | None = None               # relative to project dir
    mime: str = ""
    width: int | None = None
    height: int | None = None
    duration: float | None = None          # seconds (video / audio)
    source: AssetSource = "upload"
    origin: str = ""                       # provenance: URL, archive, photographer, licence …
    notes: str = ""                        # the user's notes: what it is, how to use it
    role: str = ""                         # free tag: logo, screenshot, b-roll, voiceover, music, style-ref, team…
    description: str = ""                  # human / AI description — the director reads this
    text: str | None = None                # for kind == "text"
    analysis: AssetAnalysis | None = None
    meta: dict = Field(default_factory=dict)   # provider, model, prompt, cost, motion spec…
    created_at: str = Field(default_factory=now_iso)


# ── creative direction ───────────────────────────────────────────────────────

class StyleKit(BaseModel):
    preset: str = "tech-keynote"
    mood: str = "confident, optimistic, energetic"
    palette: list[str] = Field(default_factory=lambda: ["#0B0F19", "#34D399", "#F8FAFC", "#818CF8"])
    font: str = "DejaVu Sans"
    grade: str = "none"                    # default colour grade applied to every clip
    motion_language: str = "smooth Ken Burns moves, quick kinetic titles, crossfades on beat"
    pacing: str = "medium"                 # slow | medium | fast
    visual_prompt: str = ""                # appended to every image / video generation prompt
    negative_prompt: str = "blurry, low quality, watermark, distorted text"
    notes: str = ""


class ScriptSection(BaseModel):
    id: str = Field(default_factory=lambda: new_id("sec"))
    title: str = ""
    voiceover: str = ""
    on_screen_text: str = ""
    visual: str = ""                       # what we should see
    duration: float = 8.0
    voice_asset_id: str | None = None


class Script(BaseModel):
    title: str = ""
    logline: str = ""
    sections: list[ScriptSection] = Field(default_factory=list)
    asset_requests: list[dict] = Field(default_factory=list)  # [{kind, prompt, purpose, model?}]


class Brief(BaseModel):
    template: str = "trailer"
    product: str = ""
    problem: str = ""
    solution: str = ""
    audience: str = ""
    key_points: str = ""
    call_to_action: str = ""
    target_duration: float = 90.0
    extra: str = ""


class ProjectContext(BaseModel):
    """What the project is about — filled by the context-analyst agent from the linked folder."""
    folder: str = ""                       # sub-folder of CONTEXT_DIR ("" = the whole folder)
    description: str = ""                  # the project, in plain words
    done_so_far: str = ""                  # progress / history found in the folder
    key_facts: list[str] = Field(default_factory=list)
    audience: str = ""
    tone: str = ""
    open_questions: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)      # files the summary is based on
    updated_at: str = ""


class Settings(BaseModel):
    aspect: str = "16:9"
    fps: int = 30
    voice_provider: str = "gradium"        # gradium | elevenlabs | openai
    voice_id: str = ""                     # provider-specific; blank = provider default
    voice_speed: float = 0.0               # gradium padding_bonus: -4 (fast) … 4 (slow)
    director_model: str = "claude-fable-5-2"
    director_effort: str = "high"
    assistant_model: str = "claude-opus-5-5"
    critic_model: str = "claude-opus-5-5"
    critic_rounds: int = 2                 # agent refine loops (writer/director/motion ⇄ critic)
    critic_threshold: int = 8              # stop refining when the critic scores ≥ this (1–10)


# ── timeline ─────────────────────────────────────────────────────────────────

class Transition(BaseModel):
    type: str = "cut"
    duration: float = 0.0


class VideoClip(BaseModel):
    id: str = Field(default_factory=lambda: new_id("vc"))
    asset_id: str | None = None            # None → solid colour card
    color: str = "#0B0F19"
    duration: float = 4.0
    trim_in: float = 0.0
    motion: str = "none"
    motion_amount: float = Field(1.0, ge=0, le=2)   # how far the camera goes; 1 is the usual
    fit: Literal["fill", "auto", "whole"] = "fill"
    focus: list[float] | None = Field(None, min_length=2, max_length=2)   # [x, y] 0 … 1: what the camera looks at (None → asset.meta.focus)
    grade: str | None = None               # None → project default
    transition: Transition = Field(default_factory=Transition)
    label: str = ""
    note: str = ""                         # director's reasoning, shown in the inspector


class OverlayClip(BaseModel):
    id: str = Field(default_factory=lambda: new_id("ov"))
    type: Literal["text", "image"] = "text"
    start: float = 0.0
    duration: float = 3.0
    text: str = ""
    asset_id: str | None = None
    style: str = "title"
    position: str = "center"
    animation: str = "fade"
    color: str | None = None               # None → palette
    scale: float = 1.0
    note: str = ""


class AudioClip(BaseModel):
    id: str = Field(default_factory=lambda: new_id("au"))
    asset_id: str
    start: float = 0.0
    duration: float | None = None          # None → full asset length
    trim_in: float = 0.0
    volume: float = 1.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    duck: bool = True                      # music only: lower under voice
    note: str = ""


class Timeline(BaseModel):
    video: list[VideoClip] = Field(default_factory=list)
    overlays: list[OverlayClip] = Field(default_factory=list)
    voice: list[AudioClip] = Field(default_factory=list)
    music: list[AudioClip] = Field(default_factory=list)
    director_summary: str = ""


class Render(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rd"))
    path: str
    quality: str = "draft"
    duration: float = 0.0
    created_at: str = Field(default_factory=now_iso)
    size_bytes: int = 0
    checkpoint_id: str | None = None       # project version this render was made from


# ── Clip Lab (per-video frame annotation + segment editing) ──────────────────

class LabFrame(BaseModel):
    id: str = Field(default_factory=lambda: new_id("fr"))
    t: float
    thumb: str                             # relative to project dir
    note: str = ""                         # user's annotation: what to do here
    suggestion: str = ""                   # AI suggestion
    action: str = ""                       # keep | cut | slow | speed | zoom | title | replace | grade


class LabOp(BaseModel):
    """One output segment. Output clip = segments concatenated in order (omitted ranges are cut)."""
    id: str = Field(default_factory=lambda: new_id("op"))
    source_asset_id: str | None = None     # None → the session's video
    start: float = 0.0
    end: float = 1.0
    speed: float = 1.0                     # 0.25 … 4
    reverse: bool = False
    motion: str = "none"
    grade: str | None = None
    text: str = ""
    text_style: str = "title"
    text_position: str = "center"
    freeze: float = 0.0                    # hold last frame for N seconds
    mute: bool = False
    note: str = ""


class LabSession(BaseModel):
    id: str = Field(default_factory=lambda: new_id("lab"))
    asset_id: str
    range_in: float = 0.0
    range_out: float | None = None
    frames: list[LabFrame] = Field(default_factory=list)
    plan: list[LabOp] = Field(default_factory=list)
    plan_summary: str = ""
    results: list[str] = Field(default_factory=list)   # asset ids produced here


class Project(BaseModel):
    id: str = Field(default_factory=lambda: new_id("pj"))
    name: str = "Untitled montage"
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)
    brief: Brief = Field(default_factory=Brief)
    style: StyleKit = Field(default_factory=StyleKit)
    script: Script = Field(default_factory=Script)
    settings: Settings = Field(default_factory=Settings)
    context: ProjectContext = Field(default_factory=ProjectContext)
    assets: list[Asset] = Field(default_factory=list)
    timeline: Timeline = Field(default_factory=Timeline)
    renders: list[Render] = Field(default_factory=list)
    lab: list[LabSession] = Field(default_factory=list)

    def lab_session(self, sid: str) -> "LabSession | None":
        return next((s for s in self.lab if s.id == sid), None)

    def asset(self, asset_id: str | None) -> Asset | None:
        if not asset_id:
            return None
        return next((a for a in self.assets if a.id == asset_id), None)


# ── timeline maths (mirrored in the frontend) ────────────────────────────────

def video_starts(tl: Timeline) -> list[float]:
    """Start time of every main-track clip. Transitions overlap the previous clip."""
    starts: list[float] = []
    t = 0.0
    for i, c in enumerate(tl.video):
        overlap = 0.0
        if i > 0 and c.transition.type != "cut":
            overlap = min(c.transition.duration, tl.video[i - 1].duration * 0.5, c.duration * 0.5)
        t = max(0.0, t - overlap)
        starts.append(t)
        t += c.duration
    return starts


def timeline_duration(proj: Project) -> float:
    tl = proj.timeline
    end = 0.0
    starts = video_starts(tl)
    if tl.video:
        end = starts[-1] + tl.video[-1].duration
    for o in tl.overlays:
        end = max(end, o.start + o.duration)
    for a in tl.voice:
        asset = proj.asset(a.asset_id)
        d = a.duration or (asset.duration if asset and asset.duration else 0) - a.trim_in
        end = max(end, a.start + max(d, 0))
    return round(end, 3)


# ── captions (pure) ──────────────────────────────────────────────────────────

def captions_srt(proj: Project) -> str:
    """SRT from caption overlays, else from voice clips' spoken text."""
    def tc(s: float) -> str:
        ms = int(round(s * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    cues = [(o.start, o.start + o.duration, o.text) for o in proj.timeline.overlays
            if o.type == "text" and o.style == "caption"]
    if not cues:
        for v in proj.timeline.voice:
            a = proj.asset(v.asset_id)
            if a and a.meta.get("text"):
                cues.append((v.start, v.start + (v.duration or a.duration or 3), a.meta["text"]))
    cues.sort()
    return "\n".join(f"{i}\n{tc(a)} --> {tc(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1))
