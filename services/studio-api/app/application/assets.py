"""
Asset Library bounded context: register media, uploads, and intake of source material.

Intake folders (INTAKE_DIR, mounted read-only) hold the raw material the user collected:

    intake/<batch>/
        clip01.mp4  photo.jpg  logo.png  interview.wav …
        manifest.csv | manifest.json | manifest.yaml     optional — columns/keys: file, title, source, notes, role
        photo.jpg.md   or  photo.md / photo.txt           optional sidecar notes for one file
        SOURCES.md / README.md                            optional batch-level notes (applied to every file)

Files are *copied* into the project (the intake folder is never modified).
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import shutil
from pathlib import Path

from studio_core import storage
from studio_core.contracts import ProbeRequest, ProbeResult
from studio_core.domain import Asset, Project

from .. import config
from ..infrastructure.repositories import logs, projects
from ..infrastructure.workers import media

MEDIA_KINDS = ("image", "video", "audio")
BATCH_NOTES = ("SOURCES.md", "sources.md", "README.md", "readme.md", "NOTES.md", "notes.md", "notes.txt")


async def probe(pid: str, asset: Asset, job_id: str | None = None) -> Asset:
    res = await media.call("/probe", ProbeRequest(project_id=pid, asset=asset), ProbeResult, job_id=job_id)
    return res.asset


async def register(pid: str, asset: Asset, job_id: str | None = None) -> Asset:
    """Probe (dimensions, duration, thumbnail) then append to the project."""
    if asset.kind in MEDIA_KINDS:
        asset = await probe(pid, asset, job_id)
    elif asset.kind == "text" and asset.text is None:
        asset.text = storage.abs_path(pid, asset.path).read_text(encoding="utf-8", errors="replace")[:20000]
    await projects.mutate(pid, lambda p: p.assets.append(asset))
    return asset


async def look_again(pid: str, wanted: set[str]) -> int:
    """Pictures and music that came in before the studio learned to look at them (faces, beats) are looked at now."""
    proj = await projects.get(pid)
    todo = [a for a in proj.assets if a.id in wanted and a.kind in ("image", "audio") and "look" not in a.meta]
    few = asyncio.Semaphore(4)

    async def one(a: Asset) -> Asset:
        async with few:
            return await probe(pid, a)
    seen = {a.id: a for a in await asyncio.gather(*(one(a) for a in todo))}

    def apply(p: Project):
        for a in p.assets:
            if a.id in seen:
                a.meta = {**a.meta, **seen[a.id].meta}
                a.width, a.height, a.thumb = seen[a.id].width, seen[a.id].height, seen[a.id].thumb
    if seen:
        await projects.mutate(pid, apply)
    return len(seen)


# ── intake ───────────────────────────────────────────────────────────────────

def _intake_dir(folder: str) -> Path:
    base = config.INTAKE_DIR.resolve()
    d = (base / folder).resolve() if folder else base
    if d != base and base not in d.parents:
        raise ValueError("folder escapes the intake directory")
    if not d.is_dir():
        raise LookupError(f"intake folder not found: {folder or '/'}")
    return d


def intake_folders() -> list[dict]:
    base = config.INTAKE_DIR
    if not base.is_dir():
        return []
    out = []
    for d in [base, *sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))]:
        files = [f for f in d.iterdir() if f.is_file() and storage.kind_for(f.name) in MEDIA_KINDS]
        if files or d != base:
            out.append({"folder": "" if d == base else d.name, "files": len(files)})
    return out


def _manifest(d: Path) -> dict[str, dict]:
    rows: list[dict] = []
    for name in ("manifest.json", "manifest.yaml", "manifest.yml", "manifest.csv", "sources.csv"):
        f = d / name
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if name.endswith(".json"):
            data = json.loads(text)
            rows = data if isinstance(data, list) else data.get("files", [])
        elif name.endswith((".yaml", ".yml")):
            import yaml
            data = yaml.safe_load(text) or []
            rows = data if isinstance(data, list) else data.get("files", [])
        else:
            rows = list(csv.DictReader(io.StringIO(text)))
        break
    out = {}
    for r in rows:
        if isinstance(r, dict):
            r = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in r.items()}
            fname = r.get("file") or r.get("filename") or r.get("name")
            if fname:
                out[fname] = r
    return out


def _sidecar(d: Path, f: Path) -> tuple[str, str]:
    """(source, notes) from photo.jpg.md / photo.md / .txt — a line `source: …` becomes the source."""
    for cand in (d / f"{f.name}.md", d / f"{f.name}.txt", d / f"{f.stem}.md", d / f"{f.stem}.txt"):
        if cand.exists() and cand != f:
            source, rest = "", []
            for line in cand.read_text(encoding="utf-8", errors="replace").strip()[:4000].splitlines():
                key, _, val = line.partition(":")
                if not source and key.strip().lower().lstrip("-* ") in ("source", "credit", "url") and val.strip():
                    source = val.strip()
                else:
                    rest.append(line)
            return source, "\n".join(rest).strip()
    return "", ""


def scan(folder: str) -> dict:
    d = _intake_dir(folder)
    manifest = _manifest(d)
    batch_notes = next(((d / n).read_text(encoding="utf-8", errors="replace").strip()[:4000]
                        for n in BATCH_NOTES if (d / n).exists()), "")
    sidecar_names = set()
    items = []
    for f in sorted(d.iterdir()):
        kind = storage.kind_for(f.name) if f.is_file() else None
        if kind not in MEDIA_KINDS:
            continue
        m = manifest.get(f.name, {})
        side_source, side = _sidecar(d, f)
        if side or side_source:
            sidecar_names.update({f"{f.name}.md", f"{f.name}.txt", f"{f.stem}.md", f"{f.stem}.txt"})
        notes = "\n\n".join(x for x in [m.get("notes", ""), side] if x)
        items.append({"file": f.name, "kind": kind, "size": f.stat().st_size, "title": m.get("title", ""),
                      "source": m.get("source") or m.get("origin") or m.get("url") or m.get("credit") or side_source,
                      "notes": notes, "role": m.get("role", ""), "rights": m.get("rights") or m.get("license", "")})
    return {"folder": folder, "path": str(d), "batch_notes": batch_notes, "manifest": bool(manifest), "items": items}


async def import_intake(pid: str, folder: str, files: list[str] | None, job=None) -> list[Asset]:
    info = scan(folder)
    d = Path(info["path"])
    chosen = [i for i in info["items"] if files is None or i["file"] in files]
    proj: Project = await projects.get(pid)
    already = {a.meta.get("intake_file") for a in proj.assets if a.source == "intake"}
    added: list[Asset] = []
    for n, item in enumerate(chosen):
        key = f"{folder}/{item['file']}"
        if key in already:
            continue
        if job:
            job.progress(n / max(1, len(chosen)), f"Importing {item['file']}")
        dest = storage.unique_path(storage.ensure_project_dirs(pid) / "assets", item["file"])
        shutil.copy2(d / item["file"], dest)
        origin = " · ".join(x for x in [item["source"], item["rights"]] if x)
        notes = "\n\n".join(x for x in [item["notes"], f"Batch notes: {info['batch_notes']}" if info["batch_notes"] else ""] if x)
        a = Asset(kind=item["kind"], name=item["title"] or item["file"], path=f"assets/{dest.name}", source="intake",
                  origin=origin, notes=notes, role=item["role"], meta={"intake_file": key})
        added.append(await register(pid, a, job.id if job else None))
    await logs.add("studio-api", "intake.imported", f"Imported {len(added)} files from intake/{folder or '.'}",
                   project_id=pid, data={"folder": folder, "assets": [a.id for a in added]})
    return added
