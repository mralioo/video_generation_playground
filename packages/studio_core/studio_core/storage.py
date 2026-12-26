"""
Shared media volume.

Every service mounts the same volume at DATA_DIR (default /data in Docker):

    DATA_DIR/projects/<project_id>/assets/   media
    DATA_DIR/projects/<project_id>/thumbs/   thumbnails, contact sheets, Clip Lab frames
    DATA_DIR/projects/<project_id>/renders/  timeline renders

Contracts only ever carry paths *relative to the project folder*; abs_path() resolves
them and refuses anything that escapes it.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import subprocess
from pathlib import Path

from .domain import Asset

_REPO_ROOT = Path(__file__).resolve().parents[min(3, len(Path(__file__).resolve().parents) - 1)]
DATA_DIR = Path(os.environ.get("STUDIO_DATA_DIR") or (_REPO_ROOT / "studio_data"))
PROJECTS_DIR = DATA_DIR / "projects"

PROJECT_ID = re.compile(r"pj_[a-f0-9]{8}")


def project_dir(pid: str) -> Path:
    if not PROJECT_ID.fullmatch(pid or ""):
        raise ValueError(f"bad project id: {pid}")
    return PROJECTS_DIR / pid


def ensure_project_dirs(pid: str) -> Path:
    d = project_dir(pid)
    for sub in ("assets", "thumbs", "renders"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def abs_path(pid: str, rel: str) -> Path:
    base = project_dir(pid).resolve()
    p = (base / rel).resolve()
    if base not in p.parents:
        raise ValueError("path escapes project")
    return p


def rel_path(pid: str, p: Path) -> str:
    return str(Path(p).resolve().relative_to(project_dir(pid).resolve()))


def safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    return stem[:80]


def unique_path(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / safe_name(name)
    i = 1
    while p.exists():
        p = folder / f"{Path(safe_name(name)).stem}_{i}{Path(name).suffix}"
        i += 1
    return p


# ── media helpers ────────────────────────────────────────────────────────────

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
TEXT_EXT = {".txt", ".md", ".srt", ".json", ".csv"}


def kind_for(filename: str, mime: str = "") -> str | None:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXT or mime.startswith("image/"):
        return "image"
    if ext in VIDEO_EXT or mime.startswith("video/"):
        return "video"
    if ext in AUDIO_EXT or mime.startswith("audio/"):
        return "audio"
    if ext in TEXT_EXT or mime.startswith("text/"):
        return "text"
    return None


def ffprobe(path: Path) -> dict:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(out.stdout or "{}")
    except Exception:
        return {}
    info: dict = {}
    fmt = data.get("format", {})
    if fmt.get("duration"):
        info["duration"] = round(float(fmt["duration"]), 3)
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and "width" not in info:
            info["width"], info["height"] = s.get("width"), s.get("height")
        if s.get("codec_type") == "audio":
            info["has_audio"] = True
    return info


def make_thumb(pid: str, asset: Asset) -> Asset:
    """Fill width/height/duration and write a small thumbnail (best-effort)."""
    src = abs_path(pid, asset.path)
    thumbs = project_dir(pid) / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    dest = thumbs / f"{asset.id}.jpg"
    asset.mime = asset.mime or (mimetypes.guess_type(src.name)[0] or "")
    try:
        if asset.kind == "image":
            from PIL import Image, ImageOps
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)      # as it was held, as every browser shows it
                asset.width, asset.height = im.size
                im = im.convert("RGB")
                im.thumbnail((640, 640))
                im.save(dest, "JPEG", quality=82)
            asset.thumb = f"thumbs/{dest.name}"
        elif asset.kind == "video":
            info = ffprobe(src)
            asset.duration = info.get("duration")
            asset.width, asset.height = info.get("width"), info.get("height")
            asset.meta["has_audio"] = info.get("has_audio", False)
            ts = min(1.0, (asset.duration or 2) / 2)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", str(ts), "-i", str(src),
                 "-frames:v", "1", "-vf", "scale=640:-2", str(dest)],
                capture_output=True, timeout=60,
            )
            if dest.exists():
                asset.thumb = f"thumbs/{dest.name}"
        elif asset.kind == "audio":
            info = ffprobe(src)
            asset.duration = info.get("duration")
            wave = thumbs / f"{asset.id}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex",
                 "aformat=channel_layouts=mono,showwavespic=s=640x120:colors=#34d399",
                 "-frames:v", "1", str(wave)],
                capture_output=True, timeout=60,
            )
            if wave.exists():
                asset.thumb = f"thumbs/{wave.name}"
        elif asset.kind == "text" and asset.text is None:
            asset.text = src.read_text(encoding="utf-8", errors="replace")[:20000]
    except Exception as exc:  # thumbnails are best-effort
        asset.meta["thumb_error"] = str(exc)[:200]
    return asset


def contact_sheet(pid: str, asset: Asset, frames: int = 9, width: int = 1280) -> tuple[str, list[float]]:
    """One JPEG grid of evenly spaced frames (with timestamps) so a vision model can 'watch' a video."""
    src = abs_path(pid, asset.path)
    dur = asset.duration or ffprobe(src).get("duration") or 1.0
    cols = 3 if frames <= 9 else 4
    rows = -(-frames // cols)
    times = [round(dur * (i + 0.5) / frames, 2) for i in range(frames)]
    tile_w = width // cols
    out = project_dir(pid) / "thumbs" / f"{asset.id}_sheet.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image, ImageDraw
    tiles = []
    for t in times:
        tmp = out.with_name(f"{asset.id}_sheet_{int(t * 1000)}.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                        "-vf", f"scale={tile_w}:-2", str(tmp)], capture_output=True, timeout=60)
        if tmp.exists():
            with Image.open(tmp) as im:
                tiles.append((t, im.convert("RGB").copy()))
            tmp.unlink(missing_ok=True)
    if not tiles:
        raise RuntimeError("could not read frames from video")
    th = max(im.height for _, im in tiles)
    sheet = Image.new("RGB", (tile_w * cols, th * rows), "#000")
    draw = ImageDraw.Draw(sheet)
    for i, (t, im) in enumerate(tiles):
        x, y = (i % cols) * tile_w, (i // cols) * th
        sheet.paste(im, (x, y))
        draw.rectangle([x, y, x + 74, y + 22], fill="#000")
        draw.text((x + 6, y + 5), f"{t:6.2f}s", fill="#fff")
    sheet.save(out, "JPEG", quality=80)
    return rel_path(pid, out), [t for t, _ in tiles]
