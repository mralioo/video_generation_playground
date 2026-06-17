"""
FastAPI backend for الهجريَّة — Hijra Video Dashboard.

Wraps existing pipeline/ modules; exposes REST API consumed by react_frontend/.
All file I/O uses the project root as the anchor (REPO_ROOT).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ── bootstrap pythonpath so pipeline/ is importable ─────────────────────────
REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from pipeline.cascade import resolve_cascade
from pipeline.compliance import (
    FACE_VIOLATION_PATTERNS,
    RESTRICTED_FIGURES,
    check_compliance,
)
from pipeline.fal_utils import download_to, upload_local_or_url
from pipeline.models import IMG_MODELS, VIDEO_MODELS
from pipeline.schema import MainPrompt, PlanPrompt, Project, Sequence

# ── constants ────────────────────────────────────────────────────────────────
PROJECT_FILE = REPO_ROOT / "hijra_project.json"
LEGACY_FILE = REPO_ROOT / "hijra_project.legacy.json"
CLIPS_FILE = REPO_ROOT / "exports" / "clips.json"
REFS_DIR = REPO_ROOT / "refs"
KF_DIR = REPO_ROOT / "keyframes"
RAW_DIR = REPO_ROOT / "raw_clips"
APPROVED_DIR = REPO_ROOT / "approved"
ASSETS_FILE = REPO_ROOT / "assets.json"

MOTION_PRESETS = [
    {"label": "Static / locked off", "text": None},
    {"label": "Slow push in", "text": "slow steady dolly push toward the subject"},
    {"label": "Slow pull out", "text": "slow dolly pull-out revealing the wider scene"},
    {"label": "Pan left", "text": "smooth pan to the left"},
    {"label": "Pan right", "text": "smooth pan to the right"},
    {"label": "Tilt up", "text": "gentle tilt upward"},
    {"label": "Tilt down", "text": "gentle tilt downward"},
    {"label": "Dolly forward", "text": "tracking dolly moving forward through the scene"},
    {"label": "Crane up", "text": "crane rising above the subject"},
    {"label": "Orbit left", "text": "slow orbit around the subject to the left"},
    {"label": "Orbit right", "text": "slow orbit around the subject to the right"},
    {"label": "Handheld drift", "text": "subtle handheld drift, organic micro-movement"},
    {"label": "Whip pan", "text": "fast whip pan transition"},
    {"label": "Rack focus", "text": "rack focus shifting from foreground to background"},
    {"label": "Aerial descent", "text": "aerial shot slowly descending toward the scene"},
    {"label": "Locked macro", "text": "locked macro framing, only the subject moves"},
]

# ── in-memory job store ──────────────────────────────────────────────────────
jobs: dict[str, dict] = {}

# ── app ──────────────────────────────────────────────────────────────────────
app = FastAPI(title="Hijra Video API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static directories so browser can load images / videos directly.
app.mount("/static/refs", StaticFiles(directory=str(REFS_DIR)), name="refs")
app.mount("/static/keyframes", StaticFiles(directory=str(KF_DIR)), name="keyframes")
app.mount("/static/raw_clips", StaticFiles(directory=str(RAW_DIR)), name="raw_clips")
app.mount("/static/approved", StaticFiles(directory=str(APPROVED_DIR)), name="approved")


# ── helpers ──────────────────────────────────────────────────────────────────

def _load_project() -> Project:
    """Load hijra_project.json; fall back to legacy only if the sequences key is absent."""
    data = json.loads(PROJECT_FILE.read_text(encoding="utf-8"))
    if "sequences" not in data and LEGACY_FILE.exists():
        data = json.loads(LEGACY_FILE.read_text(encoding="utf-8"))
    return Project(**data)


def _save_project(proj: Project) -> None:
    PROJECT_FILE.write_text(
        proj.model_dump_json(indent=2, exclude_none=True), encoding="utf-8"
    )


def _seq_id_of(plan_id: str) -> str:
    return plan_id.split("P")[0]


def _find_plan(proj: Project, plan_id: str) -> tuple[Sequence, PlanPrompt] | tuple[None, None]:
    result = proj.find_plan(plan_id)
    return result if result else (None, None)


def _scan_refs() -> list[dict]:
    cats = []
    if not REFS_DIR.exists():
        return cats
    for cat_dir in sorted(REFS_DIR.iterdir()):
        if not cat_dir.is_dir():
            continue
        images = sorted(
            f.name
            for f in cat_dir.iterdir()
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        )
        if images:
            cats.append({"name": cat_dir.name, "images": images})
    return cats


def _scan_status(proj: Project) -> dict[str, dict]:
    status: dict[str, dict] = {}
    for seq in proj.sequences:
        approved_seq = APPROVED_DIR / seq.id
        raw_seq = RAW_DIR
        for plan in seq.plans:
            bg_kf = KF_DIR / seq.id / f"{plan.id}.png"
            char_kf = KF_DIR / seq.id / f"{plan.id}_char.png"
            bg_cand = KF_DIR / seq.id / plan.id / "bg"
            char_cand = KF_DIR / seq.id / plan.id / "char"

            has_cands = (bg_cand.exists() and any(bg_cand.iterdir())) or (
                char_cand.exists() and any(char_cand.iterdir())
            )
            has_raw = any(raw_seq.glob(f"{plan.id}*.mp4")) if raw_seq.exists() else False
            has_approved = (
                (approved_seq / f"{plan.id}.mp4").exists()
                or (APPROVED_DIR / f"{plan.id}.mp4").exists()
            )

            status[plan.id] = {
                "has_keyframe": bg_kf.exists(),
                "has_char_keyframe": char_kf.exists(),
                "has_candidates": has_cands,
                "has_raw_clips": has_raw,
                "has_approved": has_approved,
                "respect_lock": plan.respect_lock,
            }
    return status


def _load_clips() -> dict[str, list]:
    if CLIPS_FILE.exists():
        return json.loads(CLIPS_FILE.read_text(encoding="utf-8"))
    return {}


def _save_clips(clips: dict) -> None:
    CLIPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CLIPS_FILE.write_text(json.dumps(clips, indent=2, ensure_ascii=False), encoding="utf-8")


def _serialise_video_model(k: str, m: dict) -> dict:
    """Drop un-serialisable Python types (e.g. `int` class in duration_type)."""
    d = {key: val for key, val in m.items() if key != "duration_type" and not callable(val)}
    return d


# ── API endpoints ─────────────────────────────────────────────────────────────

DEBUG_LOG = REPO_ROOT / "debug_frontend.log"

@app.get("/api/health")
async def health():
    return {"status": "ok"}

@app.post("/api/debug/log")
async def debug_log(payload: dict):
    import datetime
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    entry = f"[{ts}] {payload.get('msg', '')}\n"
    with open(DEBUG_LOG, "a", encoding="utf-8") as f:
        f.write(entry)
    return {"ok": True}


@app.get("/api/assets")
async def list_assets():
    if not ASSETS_FILE.exists():
        return []
    return json.loads(ASSETS_FILE.read_text(encoding="utf-8")).get("assets", [])


class AssetCreate(BaseModel):
    name: str
    name_ar: str = ""
    description: str
    type: str = "character"
    tags: list[str] = []


@app.post("/api/assets")
async def create_asset(body: AssetCreate):
    import datetime
    data: dict = {"assets": []}
    if ASSETS_FILE.exists():
        data = json.loads(ASSETS_FILE.read_text(encoding="utf-8"))
    slug = body.name.lower().replace(" ", "_").replace("-", "_")
    asset_id = slug + "_" + uuid.uuid4().hex[:6]
    asset = {
        "id": asset_id,
        "name": body.name,
        "name_ar": body.name_ar,
        "description": body.description,
        "type": body.type,
        "image_path": None,
        "tags": body.tags,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    data.setdefault("assets", []).append(asset)
    ASSETS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return asset


@app.delete("/api/assets/{asset_id}")
async def delete_asset(asset_id: str):
    if not ASSETS_FILE.exists():
        raise HTTPException(404, "assets.json not found")
    data = json.loads(ASSETS_FILE.read_text(encoding="utf-8"))
    data["assets"] = [a for a in data.get("assets", []) if a["id"] != asset_id]
    ASSETS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.post("/api/assets/{asset_id}/upload-ref")
async def upload_asset_ref(asset_id: str, file: UploadFile = File(...)):
    out_dir = REFS_DIR / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "ref.png").suffix or ".png"
    fname = asset_id + "_ref" + suffix
    dest = out_dir / fname
    dest.write_bytes(await file.read())
    return {"path": f"refs/assets/{fname}"}


class GenerateAssetImageBody(BaseModel):
    model_key: str = "nano-banana-pro"
    prompt: str | None = None
    ref_image_url: str | None = None


async def _run_generate_asset_image(job_id: str, asset_id: str, body: GenerateAssetImageBody) -> None:
    import fal_client as fc

    jobs[job_id]["status"] = "running"
    try:
        spec = IMG_MODELS.get(body.model_key)
        if not spec:
            raise ValueError(f"Unknown img model: {body.model_key}")

        fal_key = os.environ.get("FAL_KEY") or os.environ.get("FAL_API_KEY")
        if fal_key:
            os.environ["FAL_KEY"] = fal_key

        out_dir = REFS_DIR / "assets"
        out_dir.mkdir(parents=True, exist_ok=True)

        # Load asset to get description if no prompt supplied
        prompt = body.prompt or ""
        if not prompt and ASSETS_FILE.exists():
            data_r = json.loads(ASSETS_FILE.read_text(encoding="utf-8"))
            asset = next((a for a in data_r.get("assets", []) if a["id"] == asset_id), None)
            if asset:
                prompt = asset.get("description", "")

        # Number file: refs/assets/{asset_id}_01.png, _02.png ...
        existing = sorted(out_dir.glob(f"{asset_id}_[0-9][0-9].png"))
        idx = len(existing) + 1
        fname = f"{asset_id}_{str(idx).zfill(2)}.png"
        dest = out_dir / fname

        loop = asyncio.get_event_loop()
        payload: dict[str, Any] = {"prompt": prompt, **(spec.get("params") or {})}

        if body.ref_image_url and spec.get("supports_ref_image"):
            ref_local = body.ref_image_url
            if not ref_local.startswith("http"):
                ref_local = str(REPO_ROOT / ref_local)
            ref_url = await loop.run_in_executor(None, lambda: upload_local_or_url(ref_local))
            if ref_url:
                payload[spec["ref_image_param"]] = ref_url

        result = await loop.run_in_executor(None, lambda: fc.run(spec["endpoint"], arguments=payload))
        img_url = (
            result.get("images", [{}])[0].get("url")
            or result.get("image", {}).get("url")
            or result.get("url")
        )
        if not img_url:
            raise ValueError("No image URL in generation response")

        await loop.run_in_executor(None, lambda: download_to(img_url, dest))
        image_path = f"refs/assets/{fname}"

        # Update assets.json
        if ASSETS_FILE.exists():
            data_w = json.loads(ASSETS_FILE.read_text(encoding="utf-8"))
            for a in data_w.get("assets", []):
                if a["id"] == asset_id:
                    a["image_path"] = image_path
                    a.setdefault("all_images", []).append(image_path)
                    break
            ASSETS_FILE.write_text(json.dumps(data_w, ensure_ascii=False, indent=2), encoding="utf-8")

        jobs[job_id]["status"] = "done"
        jobs[job_id]["result"] = {"image_path": image_path}

    except Exception as exc:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(exc)


@app.post("/api/assets/{asset_id}/generate-image")
async def generate_asset_image(asset_id: str, body: GenerateAssetImageBody, bg: BackgroundTasks):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "queued", "asset_id": asset_id, "result": None, "error": None}
    bg.add_task(_run_generate_asset_image, job_id, asset_id, body)
    return {"job_id": job_id}


class ProjectBrief(BaseModel):
    main_idea: str
    main_characters: str = ""
    main_places: str = ""
    use_web_search: bool = False


@app.post("/api/project/generate")
async def project_generate(body: ProjectBrief):
    import re as _re
    import openai
    client = openai.AsyncOpenAI(
        api_key=os.environ.get("OPENAI_KEY") or os.environ.get("OPENAI_API_KEY")
    )
    # Determine next available sequence number so AI uses correct IDs
    proj = _load_project()
    max_seq_num = 0
    existing_seq_ids = []
    for s in proj.sequences:
        existing_seq_ids.append(s.id)
        m = _re.match(r"S(\d+)", s.id)
        if m:
            max_seq_num = max(max_seq_num, int(m.group(1)))
    next_num = max_seq_num + 1
    sid_ex = f"S{str(next_num).zfill(3)}"
    pid_ex = f"{sid_ex}P001"

    system = (
        'You are a film project planner for an Arabic historical epic about the Hijra (622 CE). '
        'Generate a structured project as JSON with this EXACT schema — no extra keys:\n'
        f'{{"sequences":[{{"id":"{sid_ex}","title_ar":"...","location":"...","description":"...",'
        f'"primary_prompt":"...","plans":[{{"id":"{pid_ex}","scene_ar":"...","plan_prompt":"...",'
        '"tier":"A","priority":"hero","duration":8,"model":"kling-fast","respect_lock":false,"notes":""}]}}]}}\n'
        f'CRITICAL: Sequence IDs MUST start from {sid_ex} and increment ({sid_ex}, '
        f'S{str(next_num+1).zfill(3)}, ...). '
        + (f'Already used IDs (DO NOT reuse): {", ".join(existing_seq_ids)}. ' if existing_seq_ids else '')
        + 'Plan IDs must be <seq_id>P001, <seq_id>P002, etc. '
        '2–5 sequences, 2–6 plans each. tier=A/B/C. priority=hero/normal/atmosphere. '
        'duration=4,6,8 or 10. respect_lock=true for restricted figures (Prophet ﷺ, companions). '
        'plan_prompt cinematic, <50 words, specific framing/light/motion. '
        'Respond ONLY with valid JSON.'
    )
    user = "\n".join(filter(None, [
        f"Main idea: {body.main_idea}",
        f"Characters: {body.main_characters}" if body.main_characters else "",
        f"Key places: {body.main_places}" if body.main_places else "",
        ("Web search task: Before generating, search for accurate historical facts about the Hijra of 622 CE, "
         "the characters listed, and the places listed. Use those verified facts to ground every sequence and plan prompt."
         if body.use_web_search else ""),
    ]))
    raw = await _openai_text(
        client, system, user, body.use_web_search,
        model_chat="gpt-4.1-mini", model_search="gpt-4o",
        max_tokens=4000, json_mode=not body.use_web_search,
    )
    try:
        return json.loads(raw)
    except Exception:
        import re
        m = re.search(r"\{[\s\S]+\}", raw)
        if m:
            try:
                return json.loads(m.group())
            except Exception:
                pass
        return {"error": "Parse failed", "raw": raw[:500]}


class SaveGeneratedBody(BaseModel):
    sequences: list[dict]


@app.post("/api/project/save-generated")
async def save_generated(body: SaveGeneratedBody):
    import re as _re
    import shutil
    if PROJECT_FILE.exists():
        shutil.copy(str(PROJECT_FILE), str(LEGACY_FILE))
    proj = _load_project()

    # Build sets of taken IDs to detect conflicts
    taken_seq = {s.id for s in proj.sequences}
    taken_plan = {p.id for s in proj.sequences for p in s.plans}

    # Find highest existing seq number for renumbering fallback
    max_seq_num = 0
    for sid in taken_seq:
        m = _re.match(r"S(\d+)", sid)
        if m:
            max_seq_num = max(max_seq_num, int(m.group(1)))
    next_seq_num = max_seq_num + 1

    new_seqs = []
    for sd in body.sequences:
        # Assign seq ID — renumber if conflicts with existing
        seq_id = sd.get("id", "")
        if not seq_id or seq_id in taken_seq:
            seq_id = f"S{str(next_seq_num).zfill(3)}"
        taken_seq.add(seq_id)
        next_seq_num = max(next_seq_num, int(_re.match(r"S(\d+)", seq_id).group(1)) if _re.match(r"S(\d+)", seq_id) else next_seq_num) + 1

        plans = []
        plan_num = 1
        for p in sd.get("plans", []):
            plan_id = p.get("id", "")
            # Always re-derive plan ID from the (possibly renumbered) seq_id
            expected = f"{seq_id}P{str(plan_num).zfill(3)}"
            if not plan_id or plan_id in taken_plan or not plan_id.startswith(seq_id):
                plan_id = expected
            taken_plan.add(plan_id)
            plan_num += 1
            plans.append(PlanPrompt(
                id=plan_id,
                scene_ar=p.get("scene_ar", ""),
                tier=p.get("tier", "A"),
                priority=p.get("priority", "normal"),
                duration=int(p.get("duration", 8)),
                model=p.get("model", "kling-fast"),
                respect_lock=bool(p.get("respect_lock", False)),
                plan_prompt=p.get("plan_prompt", ""),
                notes=p.get("notes", ""),
            ))
        new_seqs.append(Sequence(
            id=seq_id,
            title_ar=sd.get("title_ar", ""),
            location=sd.get("location", ""),
            description=sd.get("description", ""),
            primary_prompt=sd.get("primary_prompt", ""),
            plans=plans,
        ))

    # APPEND to existing — never replace
    proj.sequences = proj.sequences + new_seqs
    _save_project(proj)
    return {"ok": True, "appended": len(new_seqs), "total": len(proj.sequences)}


@app.post("/api/project/archive-reset")
async def archive_reset():
    import shutil
    if PROJECT_FILE.exists():
        shutil.copy(str(PROJECT_FILE), str(LEGACY_FILE))
    proj = _load_project()
    proj.sequences = []
    _save_project(proj)
    return {"ok": True}


@app.get("/api/project")
async def get_project():
    proj = _load_project()
    return proj.model_dump(exclude_none=True)


@app.get("/api/status")
async def get_status():
    proj = _load_project()
    return _scan_status(proj)


@app.get("/api/models")
async def get_models():
    return {
        "video_models": {k: _serialise_video_model(k, v) for k, v in VIDEO_MODELS.items()},
        "img_models": {k: _serialise_video_model(k, v) for k, v in IMG_MODELS.items()},
        "motion_presets": MOTION_PRESETS,
        "restricted_figures": RESTRICTED_FIGURES,
        "face_patterns": [p.pattern for p in FACE_VIOLATION_PATTERNS],
    }


@app.get("/api/refs")
async def get_refs():
    return _scan_refs()


@app.get("/api/clips")
async def get_clips():
    return _load_clips()


# ── Plan endpoints ────────────────────────────────────────────────────────────

class PlanSaveBody(BaseModel):
    plan_prompt: str | None = None
    negative_prompt: str | None = None
    notes: str | None = None
    model: str | None = None
    duration: int | None = None
    tier: str | None = None
    priority: str | None = None
    respect_lock: bool | None = None


@app.patch("/api/plans/{plan_id}")
async def patch_plan(plan_id: str, body: PlanSaveBody):
    proj = _load_project()
    seq, plan = _find_plan(proj, plan_id)
    if plan is None:
        raise HTTPException(404, f"Plan {plan_id} not found")
    for field, val in body.model_dump(exclude_none=True).items():
        setattr(plan, field, val)
    _save_project(proj)
    return {"ok": True}


class AiPolishBody(BaseModel):
    brief: str | None = None
    use_web_search: bool = False
    characters: str = ""
    places: str = ""


async def _openai_text(client, system: str, user: str, use_web_search: bool,
                       model_chat: str = "gpt-4.1-mini", model_search: str = "gpt-4o",
                       max_tokens: int = 300, json_mode: bool = False) -> str:
    """
    Call OpenAI.  If use_web_search=True, use the Responses API with the
    web_search_preview built-in tool so the model can look up live information.
    Otherwise fall back to Chat Completions (faster + cheaper).
    Returns the text content of the first output block.
    """
    if use_web_search:
        resp = await client.responses.create(
            model=model_search,
            instructions=system,
            input=user,
            tools=[{"type": "web_search_preview"}],
        )
        return resp.output_text.strip()
    else:
        kwargs: dict = dict(
            model=model_chat,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max_tokens,
            temperature=0.7,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = await client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content.strip()


@app.post("/api/plans/{plan_id}/ai-polish")
async def ai_polish(plan_id: str, body: AiPolishBody = AiPolishBody()):
    import openai

    proj = _load_project()
    seq, plan = _find_plan(proj, plan_id)
    if plan is None:
        raise HTTPException(404, f"Plan {plan_id} not found")

    seq_obj = next((s for s in proj.sequences if any(p.id == plan_id for p in s.plans)), None)
    input_text = (body.brief.strip() if body.brief else "") or plan.plan_prompt or ""
    client = openai.AsyncOpenAI(api_key=os.environ.get("OPENAI_KEY") or os.environ.get("OPENAI_API_KEY"))

    system = (
        "You are a cinematographer writing shot descriptions for 'The Hijra' — "
        "a 7th-century Arabic Islamic historical epic (migration of Prophet Muhammad ﷺ from Mecca to Medina).\n"
        "Task: tighten the supplied scene description into a cinematic plan prompt.\n"
        "Rules:\n"
        "- Output ≤50 words, specific framing/light/motion language\n"
        "- Restricted figures (Prophet ﷺ, Abu Bakr, Ali, etc.) shown only from behind/shadow/silhouette\n"
        "- No modern objects, no text, no watermarks\n"
        "- Return ONLY the improved prompt text, nothing else"
    )
    ctx_chars = body.characters or (seq_obj.description if seq_obj else "")
    ctx_places = body.places or (seq_obj.location if seq_obj else "")
    user = "\n".join(filter(None, [
        f"Characters in story: {ctx_chars}" if ctx_chars else "",
        f"Key places / locations: {ctx_places}" if ctx_places else "",
        f"Sequence context: {seq_obj.description}" if seq_obj else "",
        ("Web search task: Search for accurate historical facts about the characters and places listed above "
         "(7th-century Arabia, the Hijra of 622 CE). Use those facts to enrich the description, then write the prompt."
         if body.use_web_search else ""),
        f"Scene brief: {input_text}",
    ])).strip()

    polished = await _openai_text(client, system, user, body.use_web_search, max_tokens=200)
    return {"polished": polished}


# ── Slot endpoints ────────────────────────────────────────────────────────────

class SlotsBody(BaseModel):
    bg: str | None = None
    char: str | None = None
    useTransition: bool = False
    prevOverride: str | None = None


@app.get("/api/plans/{plan_id}/slots")
async def get_slots(plan_id: str):
    seq_id = _seq_id_of(plan_id)
    slots_file = KF_DIR / seq_id / plan_id / "slots.json"
    if slots_file.exists():
        return json.loads(slots_file.read_text(encoding="utf-8"))
    return {"bg": None, "char": None, "useTransition": False}


@app.post("/api/plans/{plan_id}/slots")
async def save_slots(plan_id: str, body: SlotsBody):
    seq_id = _seq_id_of(plan_id)
    slots_file = KF_DIR / seq_id / plan_id / "slots.json"
    slots_file.parent.mkdir(parents=True, exist_ok=True)
    slots_file.write_text(
        json.dumps(body.model_dump(), ensure_ascii=False), encoding="utf-8"
    )
    return {"ok": True}


@app.get("/api/plans/{plan_id}/candidates")
async def list_candidates(plan_id: str):
    seq_id = _seq_id_of(plan_id)
    result: dict[str, list[str]] = {"bg": [], "char": []}
    for slot in ("bg", "char"):
        slot_dir = KF_DIR / seq_id / plan_id / slot
        if slot_dir.exists():
            result[slot] = sorted(
                f"keyframes/{seq_id}/{plan_id}/{slot}/{f.name}"
                for f in slot_dir.iterdir()
                if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            )
    return result


@app.get("/api/keyframes/all-candidates")
async def list_all_candidates():
    """Return all generated candidates across every plan, grouped by slot."""
    IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
    result: dict[str, dict[str, list[str]]] = {}
    if not KF_DIR.exists():
        return result
    for seq_dir in sorted(KF_DIR.iterdir()):
        if not seq_dir.is_dir():
            continue
        for plan_dir in sorted(seq_dir.iterdir()):
            if not plan_dir.is_dir():
                continue
            plan_id = plan_dir.name
            plan_result: dict[str, list[str]] = {}
            for slot in ("bg", "char"):
                slot_dir = plan_dir / slot
                if slot_dir.exists() and slot_dir.is_dir():
                    imgs = sorted(
                        f"keyframes/{seq_dir.name}/{plan_id}/{slot}/{f.name}"
                        for f in slot_dir.iterdir()
                        if f.suffix.lower() in IMG_EXTS
                    )
                    if imgs:
                        plan_result[slot] = imgs
            if plan_result:
                result[plan_id] = plan_result
    return result


# ── Sequence / MAIN endpoints ─────────────────────────────────────────────────

class MainSaveBody(BaseModel):
    visual_style: str | None = None
    color_palette: str | None = None
    negative_essentials: str | None = None
    respect_rules: str | None = None
    global_directives: str | None = None


@app.patch("/api/project/main")
async def patch_main(body: MainSaveBody):
    proj = _load_project()
    for field, val in body.model_dump(exclude_none=True).items():
        setattr(proj.main_prompt, field, val)
    _save_project(proj)
    return {"ok": True}


class SeqSaveBody(BaseModel):
    title_ar: str | None = None
    description: str | None = None
    primary_prompt: str | None = None
    location: str | None = None


@app.patch("/api/sequences/{seq_id}")
async def patch_sequence(seq_id: str, body: SeqSaveBody):
    proj = _load_project()
    seq = next((s for s in proj.sequences if s.id == seq_id), None)
    if seq is None:
        raise HTTPException(404, f"Sequence {seq_id} not found")
    for field, val in body.model_dump(exclude_none=True).items():
        setattr(seq, field, val)
    _save_project(proj)
    return {"ok": True}


# ── Sequence / Plan CRUD ─────────────────────────────────────────────────────

@app.delete("/api/sequences/{seq_id}")
async def delete_sequence(seq_id: str):
    proj = _load_project()
    proj.sequences = [s for s in proj.sequences if s.id != seq_id]
    _save_project(proj)
    return {"ok": True}


@app.delete("/api/plans/{plan_id}")
async def delete_plan(plan_id: str):
    proj = _load_project()
    for seq in proj.sequences:
        seq.plans = [p for p in seq.plans if p.id != plan_id]
    _save_project(proj)
    return {"ok": True}


class ReorderBody(BaseModel):
    order: list[str]


@app.post("/api/sequences/reorder")
async def reorder_sequences(body: ReorderBody):
    proj = _load_project()
    seq_map = {s.id: s for s in proj.sequences}
    proj.sequences = [seq_map[sid] for sid in body.order if sid in seq_map]
    _save_project(proj)
    return {"ok": True}


@app.post("/api/sequences/{seq_id}/plans/reorder")
async def reorder_plans(seq_id: str, body: ReorderBody):
    proj = _load_project()
    seq = next((s for s in proj.sequences if s.id == seq_id), None)
    if not seq:
        raise HTTPException(404, f"Sequence {seq_id} not found")
    plan_map = {p.id: p for p in seq.plans}
    seq.plans = [plan_map[pid] for pid in body.order if pid in plan_map]
    _save_project(proj)
    return {"ok": True}


# ── Export endpoints ──────────────────────────────────────────────────────────

def _frames_to_tc(frames: int, fps: int = 25) -> str:
    h = frames // (fps * 3600); frames %= fps * 3600
    m = frames // (fps * 60);   frames %= fps * 60
    s = frames // fps;          f = frames % fps
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


@app.get("/api/export/manifest")
async def export_manifest():
    from fastapi.responses import JSONResponse
    proj = _load_project()
    manifest = {"project": "Hijra", "sequences": []}
    for seq in proj.sequences:
        s_obj = {"id": seq.id, "title": seq.title_ar, "location": seq.location, "plans": []}
        for plan in seq.plans:
            approved = (APPROVED_DIR / seq.id / f"{plan.id}.mp4").exists() or (APPROVED_DIR / f"{plan.id}.mp4").exists()
            has_raw = any(RAW_DIR.glob(f"{plan.id}*.mp4")) if RAW_DIR.exists() else False
            clip_path = None
            if approved:
                p1 = APPROVED_DIR / seq.id / f"{plan.id}.mp4"
                p2 = APPROVED_DIR / f"{plan.id}.mp4"
                clip_path = str(p1) if p1.exists() else str(p2)
            elif has_raw:
                clips = sorted(RAW_DIR.glob(f"{plan.id}*.mp4"))
                clip_path = str(clips[-1]) if clips else None
            s_obj["plans"].append({
                "id": plan.id, "scene": plan.scene_ar, "duration": plan.duration,
                "model": plan.model, "tier": plan.tier, "respect_lock": plan.respect_lock,
                "clip_path": clip_path, "approved": approved,
            })
        manifest["sequences"].append(s_obj)
    return JSONResponse(manifest, headers={"Content-Disposition": "attachment; filename=hijra_manifest.json"})


@app.get("/api/export/edl")
async def export_edl(fps: int = 25):
    from fastapi.responses import PlainTextResponse
    proj = _load_project()
    lines = ["TITLE:   HIJRA PROJECT", f"FCM: NON-DROP FRAME", ""]
    edit_num = 1
    rec_tc = 0
    for seq in proj.sequences:
        for plan in seq.plans:
            dur_frames = plan.duration * fps
            src_in  = _frames_to_tc(0, fps)
            src_out = _frames_to_tc(dur_frames, fps)
            rec_in  = _frames_to_tc(rec_tc, fps)
            rec_out = _frames_to_tc(rec_tc + dur_frames, fps)
            reel = plan.id.replace("-", "")[:8].ljust(8)
            lines.append(f"{str(edit_num).zfill(3)}  {reel} V     C        {src_in} {src_out} {rec_in} {rec_out}")
            lines.append(f"* FROM CLIP NAME: {plan.id}.mp4")
            lines.append(f"* COMMENT: {plan.scene_ar}")
            lines.append("")
            edit_num += 1
            rec_tc += dur_frames
    content = "\n".join(lines)
    return PlainTextResponse(content, headers={"Content-Disposition": "attachment; filename=hijra_project.edl", "Content-Type": "text/plain; charset=utf-8"})


@app.get("/api/export/fcpxml")
async def export_fcpxml(fps: int = 25):
    from fastapi.responses import Response
    proj = _load_project()
    assets_xml = []
    clips_xml = []
    offset_frames = 0
    for seq in proj.sequences:
        for plan in seq.plans:
            dur_frames = plan.duration * fps
            rid = f"r_{plan.id.replace('-','_')}"
            src = f"{plan.id}.mp4"
            assets_xml.append(
                f'    <asset id="{rid}" name="{plan.id}" src="file:///{src}" '
                f'duration="{dur_frames}/{fps}s" hasVideo="1" hasAudio="0"/>'
            )
            clips_xml.append(
                f'          <clip name="{plan.id}" ref="{rid}" '
                f'offset="{offset_frames}/{fps}s" duration="{dur_frames}/{fps}s">\n'
                f'            <!-- {plan.scene_ar} · {seq.id} -->\n'
                f'          </clip>'
            )
            offset_frames += dur_frames
    total = f"{offset_frames}/{fps}s"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.11">
  <resources>
    <format id="r1" name="FFVideoFormat720p{fps}" frameDuration="1/{fps}s" width="1280" height="720"/>
{chr(10).join(assets_xml)}
  </resources>
  <library>
    <event name="Hijra Project">
      <project name="Hijra Project">
        <sequence duration="{total}" format="r1" tcStart="0/1s" tcFormat="NDF">
          <spine>
{chr(10).join(clips_xml)}
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>"""
    return Response(xml, media_type="application/xml",
                    headers={"Content-Disposition": "attachment; filename=hijra_project.fcpxml"})


# ── AI Draft endpoint ─────────────────────────────────────────────────────────

class DraftBody(BaseModel):
    beat_text: str
    location_asset_id: str = ""
    use_web_search: bool = False
    characters: str = ""
    places: str = ""


@app.post("/api/draft/sequence")
async def draft_sequence(body: DraftBody):
    import re as _re
    import openai

    client = openai.AsyncOpenAI(api_key=os.environ.get("OPENAI_KEY") or os.environ.get("OPENAI_API_KEY"))

    # Determine next available sequence ID
    proj = _load_project()
    max_seq_num = 0
    taken_ids = []
    for s in proj.sequences:
        taken_ids.append(s.id)
        m = _re.match(r"S(\d+)", s.id)
        if m:
            max_seq_num = max(max_seq_num, int(m.group(1)))
    next_num = max_seq_num + 1
    sid = f"S{str(next_num).zfill(3)}"

    system = (
        "You are a cinematographer drafting ONE sequence for 'The Hijra' — a 7th-century Islamic epic. "
        "Return structured JSON with EXACTLY these fields — no extra keys:\n"
        f'{{"id":"{sid}","title_ar":"...","location":"...","description":"...","primary_prompt":"...",'
        f'"plans":[{{"id":"{sid}P001","scene_ar":"...","tier":"A","priority":"hero","duration":8,'
        '"model":"kling-fast","respect_lock":false,"plan_prompt":"...","notes":""}}]}}\n'
        f'CRITICAL: id MUST be exactly "{sid}". '
        + (f'Already-used IDs (never reuse): {", ".join(taken_ids)}. ' if taken_ids else '')
        + "Plan IDs: <seq_id>P001, P002, etc. 2–6 plans. "
        "tier=A/B/C. priority=hero/normal/atmosphere. duration=6/8/10. "
        "respect_lock=true for restricted figures (Prophet ﷺ, companions shown directly). "
        "plan_prompt ≤50 words, cinematic, specific framing/light/motion. "
        "Return ONLY valid JSON — no prose."
    )
    user = "\n".join(filter(None, [
        f"Characters in story: {body.characters}" if body.characters else "",
        f"Key places: {body.places}" if body.places else "",
        ("Search for accurate historical facts about this Hijra scene (622 CE), "
         "the characters and places listed, before drafting. Use verified details.\n"
         if body.use_web_search else ""),
        f"Scene beat: {body.beat_text}",
    ]))

    raw = await _openai_text(
        client, system, user, body.use_web_search,
        model_chat="gpt-4.1", model_search="gpt-4o",
        max_tokens=1400, json_mode=not body.use_web_search,
    )
    try:
        result = json.loads(raw)
    except Exception:
        import re
        m = re.search(r"\{[\s\S]+\}", raw)
        if m:
            try:
                result = json.loads(m.group())
            except Exception:
                result = {"error": "Parse failed", "raw": raw}
        else:
            result = {"error": "Parse failed", "raw": raw}
    return result


# ── Clip endpoints ────────────────────────────────────────────────────────────

@app.post("/api/clips/{plan_id}/{filename}/approve")
async def approve_clip(plan_id: str, filename: str):
    raw = RAW_DIR / filename
    if not raw.exists():
        raw = RAW_DIR / plan_id / filename
    seq_id = _seq_id_of(plan_id)
    dest = APPROVED_DIR / seq_id
    dest.mkdir(parents=True, exist_ok=True)
    dest_file = dest / f"{plan_id}.mp4"
    if raw.exists():
        shutil.copy2(str(raw), str(dest_file))

    clips = _load_clips()
    if plan_id in clips:
        for c in clips[plan_id]:
            c["approved"] = c["filename"] == filename
    _save_clips(clips)
    return {"ok": True, "path": str(dest_file)}


class NoteBody(BaseModel):
    notes: str


@app.patch("/api/clips/{plan_id}/{filename}/notes")
async def update_clip_notes(plan_id: str, filename: str, body: NoteBody):
    clips = _load_clips()
    if plan_id in clips:
        for c in clips[plan_id]:
            if c["filename"] == filename:
                c["notes"] = body.notes
    _save_clips(clips)
    return {"ok": True}


# ── Video generation ──────────────────────────────────────────────────────────

class GenerateVideoBody(BaseModel):
    plan_id: str
    prompt: str
    model_key: str
    duration: int
    bg_kf_path: str | None = None
    char_kf_path: str | None = None
    use_transition: bool = False
    transition_kf_path: str | None = None
    negative_prompt: str = ""
    extra_ref_paths: list[str] = []


async def _run_generate_video(job_id: str, body: GenerateVideoBody) -> None:
    import fal_client as fc

    jobs[job_id]["status"] = "running"
    t0 = time.time()
    try:
        spec = VIDEO_MODELS.get(body.model_key)
        if spec is None:
            raise ValueError(f"Unknown model: {body.model_key}")

        fal_key = os.environ.get("FAL_KEY") or os.environ.get("FAL_API_KEY")
        if fal_key:
            os.environ["FAL_KEY"] = fal_key

        # Upload keyframe files to CDN
        bg_url = upload_local_or_url(body.bg_kf_path)
        char_url = upload_local_or_url(body.char_kf_path)
        trans_url = upload_local_or_url(body.transition_kf_path)
        # Only upload extra refs if the model actually uses them
        if spec.get("supports_refs") and body.extra_ref_paths:
            extra_ref_urls = [upload_local_or_url(p) for p in body.extra_ref_paths if p]
            extra_ref_urls = [u for u in extra_ref_urls if u]
        else:
            extra_ref_urls = []

        kf_param = spec["keyframe_param"]
        ref_style = spec.get("ref_style")

        # Guard: some models are i2v only and need a keyframe image
        if spec.get("requires_keyframe") and not bg_url:
            raise ValueError(
                f"Model '{body.model_key}' requires a BG keyframe image. "
                "Set a BG slot in step 2 (Keyframe) before generating."
            )

        # Choose endpoint based on whether we have a keyframe image
        if bg_url:
            endpoint = spec["endpoint_i2v"]
            mode = "i2v"
        else:
            endpoint = spec.get("endpoint_t2v") or spec["endpoint_i2v"]
            mode = "t2v"

        # Snap to nearest valid duration if model has discrete steps (e.g. LTX: 4/6/8 only)
        raw_dur = body.duration
        valid_durs = spec.get("valid_durations")
        if valid_durs:
            raw_dur = min(valid_durs, key=lambda d: abs(d - raw_dur))

        # Duration: some models need "8s" format, others plain int or str
        suffix = spec.get("duration_suffix", "")
        duration_val = (str(raw_dur) + suffix) if spec["duration_type"] is str else raw_dur

        # Build API payload
        payload: dict[str, Any] = {
            "prompt": body.prompt,
            "duration": duration_val,
        }

        if spec.get("supports_negative") and body.negative_prompt:
            payload["negative_prompt"] = body.negative_prompt

        if spec.get("extra_args"):
            payload.update(spec["extra_args"])

        if bg_url:
            payload[kf_param] = bg_url

        if ref_style == "elements" and (char_url or trans_url or extra_ref_urls):
            # Kling elements API requires frontal_image_url + reference_image_urls together.
            # Use char portrait as frontal; remaining refs go into reference_image_urls.
            side_refs = [u for u in [trans_url] if u] + extra_ref_urls
            frontal = char_url or (side_refs.pop(0) if side_refs else None)
            if frontal:
                side_refs = side_refs[:spec.get("max_refs", 9)]
                payload["elements"] = [{
                    "frontal_image_url": frontal,
                    "reference_image_urls": side_refs if side_refs else [frontal],
                }]
                endpoint = spec.get("endpoint_ref") or endpoint
                mode = "ref"
        elif ref_style == "image_urls" and (char_url or trans_url or extra_ref_urls):
            ref_list = [bg_url] + [u for u in [char_url, trans_url] if u] + extra_ref_urls
            payload["image_urls"] = [u for u in ref_list if u][:spec.get("max_refs", 9)]
            if not bg_url and kf_param in payload:
                del payload[kf_param]
            endpoint = spec.get("endpoint_ref") or endpoint
            mode = "ref"

        # Submit to fal.ai (blocking inside this async task)
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: fc.run(endpoint, arguments=payload),
        )

        video_url = (
            result.get("video", {}).get("url")
            or (result.get("videos") or [{}])[0].get("url")
            or result.get("url")
        )

        elapsed = int(time.time() - t0)
        plan_id = body.plan_id
        seq_id = _seq_id_of(plan_id)
        fname = f"{plan_id}_{body.model_key}_{int(time.time())}.mp4"
        dest = RAW_DIR / fname
        dest.parent.mkdir(parents=True, exist_ok=True)

        if video_url:
            await loop.run_in_executor(None, lambda: download_to(video_url, dest))

        proj = _load_project()
        _, plan = _find_plan(proj, plan_id)
        seq = next((s for s in proj.sequences if s.id == seq_id), None)

        rec = {
            "scene_id": plan_id,
            "scene_ar": plan.scene_ar if plan else "",
            "filename": fname,
            "model_key": body.model_key,
            "model_label": spec["label"],
            "endpoint": endpoint,
            "mode": mode,
            "duration_s": body.duration,
            "prompt": body.prompt,
            "bg_kf_path": body.bg_kf_path or "",
            "char_kf_path": body.char_kf_path or "",
            "transition_kf_path": body.transition_kf_path or "",
            "cost_usd": round(spec["cost_per_sec"] * body.duration, 4),
            "elapsed_s": elapsed,
            "generated_at": time.strftime("%Y-%m-%d %H:%M"),
            "approved": False,
            "notes": "",
            "ref_urls": [],
            "video_url": video_url or "",
        }

        clips = _load_clips()
        clips.setdefault(plan_id, []).append(rec)
        _save_clips(clips)

        jobs[job_id]["status"] = "done"
        jobs[job_id]["result"] = rec

    except Exception as exc:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(exc)


@app.post("/api/generate/video")
async def start_video_generation(body: GenerateVideoBody, bg: BackgroundTasks):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "queued", "plan_id": body.plan_id, "result": None, "error": None}
    bg.add_task(_run_generate_video, job_id, body)
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "Job not found")
    return jobs[job_id]


# ── Keyframe image generation ─────────────────────────────────────────────────

class GenerateKfBody(BaseModel):
    plan_id: str
    slot: str
    prompt: str
    model_key: str = "nano-banana-pro"
    n: int = 4
    ref_image_path: str | None = None


async def _run_generate_kf(job_id: str, body: GenerateKfBody) -> None:
    import fal_client as fc

    jobs[job_id]["status"] = "running"
    try:
        spec = IMG_MODELS.get(body.model_key)
        if spec is None:
            raise ValueError(f"Unknown img model: {body.model_key}")

        fal_key = os.environ.get("FAL_KEY") or os.environ.get("FAL_API_KEY")
        if fal_key:
            os.environ["FAL_KEY"] = fal_key

        seq_id = _seq_id_of(body.plan_id)
        out_dir = KF_DIR / seq_id / body.plan_id / body.slot
        out_dir.mkdir(parents=True, exist_ok=True)

        loop = asyncio.get_event_loop()

        paths = []
        for i in range(body.n):
            payload: dict[str, Any] = {"prompt": body.prompt, **(spec.get("params") or {})}
            if body.ref_image_path and spec.get("supports_ref_image"):
                ref_url = await loop.run_in_executor(
                    None, lambda: upload_local_or_url(body.ref_image_path)
                )
                if ref_url:
                    payload[spec["ref_image_param"]] = ref_url

            result = await loop.run_in_executor(
                None, lambda: fc.run(spec["endpoint"], arguments=payload)
            )
            img_url = (
                result.get("images", [{}])[0].get("url")
                or result.get("image", {}).get("url")
                or result.get("url")
            )
            if img_url:
                fname = f"{str(i + 1).zfill(2)}.png"
                dest = out_dir / fname
                await loop.run_in_executor(None, lambda: download_to(img_url, dest))
                paths.append(f"keyframes/{seq_id}/{body.plan_id}/{body.slot}/{fname}")

        jobs[job_id]["status"] = "done"
        jobs[job_id]["result"] = {"paths": paths, "slot": body.slot}

    except Exception as exc:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(exc)


@app.post("/api/generate/keyframe")
async def start_kf_generation(body: GenerateKfBody, bg: BackgroundTasks):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "queued", "plan_id": body.plan_id, "result": None, "error": None}
    bg.add_task(_run_generate_kf, job_id, body)
    return {"job_id": job_id}
