"""
Service contracts — every message that crosses a service boundary.

Python services import these models directly. Node services (agents, motion) validate
against the JSON Schemas exported to contracts/schema/ (`make contracts`).

Conventions
  * media is never sent inline: messages carry paths relative to the project folder on the
    shared volume (see storage.py)
  * every worker request may carry `credentials` (provider → key) and a `callback_url`
    where the worker POSTs `Progress` messages for long jobs
  * failures come back as HTTP 422 with `WorkerFailure`
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .domain import (
    Asset, AssetAnalysis, Brief, LabFrame, LabOp, Project, ProjectContext, Script, StyleKit, Timeline, now_iso,
)

CONTRACTS_VERSION = "1.0"


# ── envelope ─────────────────────────────────────────────────────────────────

class WorkerRequest(BaseModel):
    project_id: str
    job_id: str | None = None
    callback_url: str | None = None        # POST Progress here
    credentials: dict[str, str] = Field(default_factory=dict, repr=False)


class Progress(BaseModel):
    job_id: str
    progress: float = 0.0                  # 0 … 1
    message: str = ""


class WorkerFailure(BaseModel):
    error: str
    kind: str = "worker_error"


class MediaResult(BaseModel):
    path: str                              # relative to project dir
    duration: float | None = None
    meta: dict = Field(default_factory=dict)


# ── media service (ffmpeg) ───────────────────────────────────────────────────

class ProbeRequest(WorkerRequest):
    asset: Asset


class ProbeResult(BaseModel):
    asset: Asset


class ContactSheetRequest(WorkerRequest):
    asset: Asset
    frames: int = 9
    width: int = 1280


class ContactSheetResult(BaseModel):
    path: str
    times: list[float]


class RenderRequest(WorkerRequest):
    project: Project
    quality: Literal["draft", "final"] = "draft"


class RenderResult(BaseModel):
    path: str
    duration: float
    size_bytes: int


class FramesRequest(WorkerRequest):
    project: Project
    session_id: str
    mode: Literal["interval", "count", "scene"] = "interval"
    value: float = 1.0
    only_range: bool = False


class FramesResult(BaseModel):
    frames: list[LabFrame]


class StillRequest(WorkerRequest):
    project: Project
    asset_id: str
    t: float
    tag: str = "frame"


class LabApplyRequest(WorkerRequest):
    project: Project
    session_id: str
    ops: list[LabOp]


# ── generation service (fal.ai / OpenAI) ─────────────────────────────────────

class ImageRequest(WorkerRequest):
    prompt: str
    model: str = "nano-banana-2"
    aspect: str = "16:9"
    ref_path: str | None = None


class VideoRequest(WorkerRequest):
    prompt: str
    model: str = "kling-fast"
    duration: int = 5
    aspect: str = "16:9"
    image_path: str | None = None
    negative: str = ""


class BridgeRequest(WorkerRequest):
    prompt: str
    model: str = "veo-3.1"
    duration: float = 6.0
    aspect: str = "16:9"
    first_path: str
    last_path: str
    negative: str = ""


class MusicRequest(WorkerRequest):
    prompt: str
    model: str = "elevenlabs-music"
    seconds: int = 60


# ── voice service ────────────────────────────────────────────────────────────

VoiceProvider = Literal["gradium", "elevenlabs", "openai"]


class VoiceRequest(WorkerRequest):
    text: str
    provider: VoiceProvider = "gradium"
    voice_id: str = ""
    direction: str = ""                    # delivery notes (OpenAI instructions)
    speed: float = 0.0                     # gradium padding_bonus (-4 fast … 4 slow)


class VoiceListRequest(BaseModel):
    provider: VoiceProvider = "gradium"
    credentials: dict[str, str] = Field(default_factory=dict, repr=False)


class Voice(BaseModel):
    id: str
    name: str
    language: str = ""
    gender: str = ""
    description: str = ""


# ── motion service (HTML → video) ────────────────────────────────────────────

MotionKind = Literal["title_card", "lower_third", "kinetic_text", "end_card", "logo_reveal",
                     "stat", "transition", "map", "custom"]


class MotionSpec(BaseModel):
    """A motion graphic is a self-contained HTML document animated with CSS / Web Animations.

    The renderer pauses every animation and seeks it frame by frame (document.getAnimations()),
    and also calls window.__seek(t) if the page defines it (for canvas / JS-driven motion).
    """
    kind: MotionKind = "custom"
    title: str = ""
    html: str
    duration: float = 5.0
    width: int = 1920
    height: int = 1080
    fps: int = 30


class MotionRenderRequest(WorkerRequest):
    spec: MotionSpec
    name: str = "motion"


class MotionRenderResult(BaseModel):
    path: str
    poster: str
    duration: float
    frames: int


class MotionPreviewRequest(WorkerRequest):
    spec: MotionSpec
    times: list[float] = Field(default_factory=lambda: [0.5, 1.5, 3.0])


class MotionPreviewResult(BaseModel):
    sheet: str                             # one contact sheet with every requested time
    console_errors: list[str] = Field(default_factory=list)


# ── agents service (OpenWorker harness) ──────────────────────────────────────

AgentRole = Literal["context_analyst", "asset_analyst", "scriptwriter", "director", "motion_designer", "critic"]
WorkflowName = Literal["understand_context", "analyze_assets", "write_script", "direct_cut",
                       "motion_graphics", "full_pipeline"]


class MotionRequestItem(BaseModel):
    kind: MotionKind = "title_card"
    brief: str                             # what the graphic should say / do
    duration: float = 4.0
    add_to_timeline: bool = True


class WorkflowOptions(BaseModel):
    rounds: int = 2                        # max refine loops with the critic
    threshold: int = 8                     # critic score that ends refining
    models: dict[str, str] = Field(default_factory=dict)   # role → model id (claude-* / gpt-*)
    asset_ids: list[str] | None = None     # analyze_assets: subset (None = all not yet analyzed)
    motion: list[MotionRequestItem] = Field(default_factory=list)
    voice: bool = True                     # full_pipeline: generate voice-over
    render: bool = True                    # full_pipeline: draft render at the end


class WorkflowRunRequest(BaseModel):
    run_id: str
    project_id: str
    workflow: WorkflowName
    instruction: str = ""
    options: WorkflowOptions = Field(default_factory=WorkflowOptions)
    studio_url: str                        # where agents call back (tools, events)
    credentials: dict[str, str] = Field(default_factory=dict, repr=False)


AgentEventType = Literal["run_started", "step_started", "step_finished", "tool", "message", "critique",
                         "checkpoint", "usage", "warning", "error", "run_finished"]


class AgentEvent(BaseModel):
    run_id: str
    project_id: str
    type: AgentEventType
    agent: str = ""
    step: str = ""
    message: str = ""
    data: dict = Field(default_factory=dict)
    ts: str = Field(default_factory=now_iso)


class Critique(BaseModel):
    score: int = Field(ge=1, le=10)
    verdict: Literal["approve", "revise"]
    strengths: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    directions: str = ""                   # concrete instructions for the next revision


class StepResult(BaseModel):
    step: str
    agent: str
    status: Literal["completed", "failed", "skipped"]
    rounds: int = 1
    score: int | None = None
    summary: str = ""


class WorkflowRunResult(BaseModel):
    run_id: str
    status: Literal["completed", "failed", "cancelled"]
    summary: str = ""
    steps: list[StepResult] = Field(default_factory=list)
    usage: dict = Field(default_factory=dict)
    error: str | None = None


# ── agent tool payloads (agents → studio-api /internal) ──────────────────────

class ContextUpdate(BaseModel):
    context: ProjectContext
    brief: Brief | None = None             # optional: fill empty brief fields


class AssetAnalysisUpdate(BaseModel):
    asset_id: str
    analysis: AssetAnalysis
    description: str = ""
    role: str = ""


class ScriptUpdate(BaseModel):
    script: Script
    style: StyleKit | None = None
    note: str = ""


class TimelineUpdate(BaseModel):
    timeline: Timeline
    note: str = ""


class MotionCreate(BaseModel):
    spec: MotionSpec
    name: str = ""
    add_to_timeline: bool = False
    at: float | None = None                # main-track position in seconds (None = append)


EXPORTED = [
    Project, Asset, AssetAnalysis, ProjectContext, Brief, Script, StyleKit, Timeline,
    Progress, WorkerFailure, MediaResult, MotionSpec, MotionRenderRequest, MotionRenderResult,
    MotionPreviewRequest, MotionPreviewResult, WorkflowRunRequest, WorkflowRunResult, AgentEvent, Critique,
    ContextUpdate, AssetAnalysisUpdate, ScriptUpdate, TimelineUpdate, MotionCreate, StepResult,
]
