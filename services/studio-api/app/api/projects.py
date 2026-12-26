"""Production context: projects (aggregate CRUD), assets, intake, project-context folder."""
from __future__ import annotations

import json
import shutil

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from studio_core import storage
from studio_core.domain import (
    Asset, AssetAnalysis, Brief, LabSession, Project, ProjectContext, Script, Settings, StyleKit, Timeline,
    captions_srt, new_id,
)

from ..application import assets as asset_app, brain, context as context_app, history, jobs
from ..domain.arrange import Look, arrange
from ..domain.rules import new_project, remove_asset
from ..infrastructure.repositories import logs, projects
from ..infrastructure.workers import WorkerCallError
from .deps import load

router = APIRouter(prefix="/api/studio", tags=["projects"])


# ── projects ─────────────────────────────────────────────────────────────────

@router.get("/projects")
async def list_projects():
    return await projects.list()


class NewProject(BaseModel):
    name: str = "Untitled montage"
    template: str = "trailer"
    aspect: str = "16:9"


@router.post("/projects")
async def create_project(body: NewProject):
    proj = new_project(body.name, body.template, body.aspect)
    storage.ensure_project_dirs(proj.id)
    await projects.create(proj)
    await logs.add("studio-api", "project.created", proj.name, project_id=proj.id, data={"template": body.template})
    await history.checkpoint(proj.id, "Project created", kind="auto", step="create")
    return proj.model_dump()


@router.get("/projects/{pid}")
async def get_project(pid: str):
    return (await load(pid)).model_dump()


class ProjectPatch(BaseModel):
    name: str | None = None
    brief: Brief | None = None
    style: StyleKit | None = None
    script: Script | None = None
    settings: Settings | None = None
    context: ProjectContext | None = None
    timeline: Timeline | None = None
    lab: list[LabSession] | None = None


@router.patch("/projects/{pid}")
async def patch_project(pid: str, body: ProjectPatch):
    await load(pid)
    fields = [k for k, v in body if v is not None]

    def apply(p: Project):
        for k in fields:
            setattr(p, k, getattr(body, k))
    return (await projects.mutate(pid, apply)).model_dump()


class Arrange(BaseModel):
    look: Look = "smooth"
    seconds: float | None = Field(None, ge=1.2, le=20)      # for each picture; empty: as the style has it
    beats: bool = False
    ids: list[str] | None = None                            # only these shots


@router.post("/projects/{pid}/arrange")
async def arrange_shots(pid: str, body: Arrange):
    """Transitions, camera and lengths in one style. No model and nothing outside; the answer is a proposal and saves no timeline."""
    p = await load(pid)
    used = {c.asset_id for c in [*p.timeline.video, *p.timeline.music] if c.asset_id}
    try:
        learned = await asset_app.look_again(pid, used)
    except WorkerCallError as error:
        raise HTTPException(502, f"The pictures could not be looked at: {error}")
    timeline, notes = arrange(await load(pid), body.look, body.seconds, body.beats, body.ids)
    return {"timeline": timeline.model_dump(), "notes": notes, "learned": learned}


@router.delete("/projects/{pid}")
async def delete_project(pid: str):
    await load(pid)
    await projects.delete(pid)
    shutil.rmtree(storage.project_dir(pid), ignore_errors=True)
    return {"ok": True}


@router.post("/projects/{pid}/duplicate")
async def duplicate_project(pid: str):
    src = await load(pid)
    copy = src.model_copy(deep=True)
    copy.id = new_id("pj")
    copy.name = src.name + " (copy)"
    copy.renders = []
    shutil.copytree(storage.project_dir(pid), storage.project_dir(copy.id), ignore=shutil.ignore_patterns("renders"),
                    dirs_exist_ok=True)
    storage.ensure_project_dirs(copy.id)
    await projects.create(copy)
    await history.checkpoint(copy.id, f"Duplicated from {src.name}", kind="auto", step="duplicate")
    return copy.model_dump()


@router.get("/projects/{pid}/captions.srt")
async def captions(pid: str):
    proj = await load(pid)
    return PlainTextResponse(captions_srt(proj), headers={
        "Content-Disposition": f'attachment; filename="{storage.safe_name(proj.name)}.srt"'})


@router.get("/projects/{pid}/export.json")
async def export_json(pid: str):
    proj = await load(pid)
    return Response(json.dumps(proj.model_dump(mode="json"), indent=2), media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{storage.safe_name(proj.name)}.montage.json"'})


# ── assets ───────────────────────────────────────────────────────────────────

@router.post("/projects/{pid}/assets")
async def upload_assets(pid: str, files: list[UploadFile] = File(...), origin: str = Form(""), notes: str = Form("")):
    await load(pid)
    added = []
    for f in files:
        kind = storage.kind_for(f.filename or "", f.content_type or "")
        if not kind:
            continue
        dest = storage.unique_path(storage.ensure_project_dirs(pid) / "assets", f.filename or "upload")
        with dest.open("wb") as out:
            while chunk := await f.read(1 << 20):
                out.write(chunk)
        added.append(await asset_app.register(pid, Asset(kind=kind, name=f.filename or dest.name,
                                                          path=f"assets/{dest.name}", mime=f.content_type or "",
                                                          source="upload", origin=origin, notes=notes)))
    if not added:
        raise HTTPException(400, "no supported files (images, video, audio, text)")
    await logs.add("studio-api", "assets.uploaded", f"{len(added)} file(s)", project_id=pid,
                   data={"assets": [a.id for a in added]})
    return (await projects.get(pid)).model_dump()


class TextAsset(BaseModel):
    name: str
    text: str
    role: str = "notes"


@router.post("/projects/{pid}/assets/text")
async def add_text_asset(pid: str, body: TextAsset):
    await load(pid)
    dest = storage.unique_path(storage.ensure_project_dirs(pid) / "assets", storage.safe_name(body.name) + ".md")
    dest.write_text(body.text, encoding="utf-8")
    a = Asset(kind="text", name=body.name, path=f"assets/{dest.name}", text=body.text, role=body.role,
              mime="text/markdown")
    return (await projects.mutate(pid, lambda p: p.assets.append(a))).model_dump()


class AssetPatch(BaseModel):
    name: str | None = None
    role: str | None = None
    description: str | None = None
    text: str | None = None
    origin: str | None = None
    notes: str | None = None
    analysis: AssetAnalysis | None = None


@router.patch("/projects/{pid}/assets/{aid}")
async def patch_asset(pid: str, aid: str, body: AssetPatch):
    proj = await load(pid)
    if not proj.asset(aid):
        raise HTTPException(404, "asset not found")
    fields = [k for k, v in body if v is not None]

    def apply(p: Project):
        a = p.asset(aid)
        for k in fields:
            setattr(a, k, getattr(body, k))
    return (await projects.mutate(pid, apply)).model_dump()


@router.delete("/projects/{pid}/assets/{aid}")
async def delete_asset(pid: str, aid: str):
    proj = await load(pid)
    a = proj.asset(aid)
    if not a:
        raise HTTPException(404, "asset not found")
    proj = await projects.mutate(pid, lambda p: remove_asset(p, aid))
    # files stay on disk while a checkpoint may still reference the asset; only the thumbnail goes
    if a.thumb:
        try:
            storage.abs_path(pid, a.thumb).unlink(missing_ok=True)
        except ValueError:
            pass
    await logs.add("studio-api", "asset.removed", a.name, project_id=pid, data={"asset_id": aid})
    return proj.model_dump()


@router.post("/projects/{pid}/assets/{aid}/describe")
async def describe(pid: str, aid: str):
    proj = await load(pid)
    if not proj.asset(aid):
        raise HTTPException(404, "asset not found")

    async def work(job):
        import asyncio
        res = await asyncio.to_thread(brain.describe_asset, proj, aid)

        def apply(p: Project):
            a = p.asset(aid)
            if a:
                a.description = res["description"]
                a.role = a.role or res["role"]
        await projects.mutate(pid, apply)
        return res
    return await jobs.start("describe", pid, f"Describe {proj.asset(aid).name}", work)


# ── intake (source material folder) ──────────────────────────────────────────

@router.get("/intake")
async def intake_folders():
    return {"folders": asset_app.intake_folders()}


@router.get("/intake/scan")
async def intake_scan(folder: str = ""):
    try:
        return asset_app.scan(folder)
    except (LookupError, ValueError) as e:
        raise HTTPException(404, str(e))


class IntakeImport(BaseModel):
    folder: str = ""
    files: list[str] | None = None
    analyze: bool = False


@router.post("/projects/{pid}/intake/import")
async def intake_import(pid: str, body: IntakeImport):
    await load(pid)

    async def work(job):
        added = await asset_app.import_intake(pid, body.folder, body.files, job)
        run = None
        if body.analyze and added:
            from studio_core.contracts import WorkflowOptions
            from ..application import crew
            run = await crew.start_run(pid, "analyze_assets", "", WorkflowOptions(asset_ids=[a.id for a in added]))
        return {"assets": [a.model_dump() for a in added], "run": run}
    return await jobs.start("intake", pid, f"Import intake/{body.folder or '.'}", work)


# ── project context folder ───────────────────────────────────────────────────

@router.get("/context")
async def context_folders():
    return {"folders": context_app.folders()}


@router.get("/context/files")
async def context_files(folder: str = ""):
    try:
        return context_app.list_files(folder)
    except (LookupError, ValueError) as e:
        raise HTTPException(404, str(e))


@router.get("/context/file")
async def context_file(path: str, folder: str = "", offset: int = 0):
    try:
        return context_app.read_file(folder, path, 40000, offset)
    except (LookupError, ValueError) as e:
        raise HTTPException(404, str(e))
