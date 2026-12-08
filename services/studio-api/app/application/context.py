"""
Project context: a folder of the user's real project (docs, notes, code, decks) mounted read-only
at CONTEXT_DIR. The context-analyst agent reads it and writes Project.context (+ fills the brief).
"""
from __future__ import annotations

from pathlib import Path

from .. import config

TEXT_EXT = {".md", ".txt", ".rst", ".adoc", ".org", ".json", ".yaml", ".yml", ".toml", ".ini", ".csv", ".tsv",
            ".html", ".htm", ".xml", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".rb",
            ".php", ".cs", ".swift", ".c", ".h", ".cpp", ".sql", ".sh", ".css", ".scss", ".ipynb", ".srt", ".vtt",
            ".env.example", ".cfg", ".tex"}
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm", ".pdf", ".pptx", ".key", ".docx"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".cache", "target",
             ".idea", ".vscode", "coverage"}
PRIORITY = ("readme", "overview", "pitch", "about", "summary", "roadmap", "changelog", "notes", "brief", "plan",
            "spec", "architecture", "progress", "status", "todo")
MAX_FILES = 600


def _root(folder: str) -> Path:
    base = config.CONTEXT_DIR.resolve()
    d = (base / folder).resolve() if folder else base
    if d != base and base not in d.parents:
        raise ValueError("folder escapes the context directory")
    if not d.is_dir():
        raise LookupError(f"context folder not found: {folder or '/'} (mount your project folder at CONTEXT_DIR)")
    return d


def folders() -> list[str]:
    base = config.CONTEXT_DIR
    if not base.is_dir():
        return []
    return [""] + sorted(p.name for p in base.iterdir() if p.is_dir() and p.name not in SKIP_DIRS
                         and not p.name.startswith("."))


def _score(rel: str) -> tuple:
    name = rel.lower()
    pri = next((i for i, k in enumerate(PRIORITY) if k in Path(name).name), len(PRIORITY))
    return (rel.count("/"), pri, name)


def list_files(folder: str) -> dict:
    root = _root(folder)
    files, media, truncated = [], [], False
    for p in root.rglob("*"):
        if any(part in SKIP_DIRS or part.startswith(".") for part in p.relative_to(root).parts[:-1]):
            continue
        if not p.is_file():
            continue
        rel = str(p.relative_to(root))
        ext = p.suffix.lower()
        size = p.stat().st_size
        if ext in TEXT_EXT or p.name.lower() in ("readme", "license", "makefile", "dockerfile"):
            files.append({"path": rel, "size": size})
        elif ext in MEDIA_EXT:
            media.append({"path": rel, "size": size})
        if len(files) + len(media) > MAX_FILES:
            truncated = True
            break
    files.sort(key=lambda f: _score(f["path"]))
    return {"folder": folder, "root": str(root), "files": files, "media": media[:200], "truncated": truncated}


def read_file(folder: str, rel: str, max_chars: int = 40000, offset: int = 0) -> dict:
    root = _root(folder)
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        raise LookupError(f"file not found: {rel}")
    text = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix == ".ipynb":
        import json
        try:
            nb = json.loads(text)
            text = "\n\n".join("".join(c.get("source", [])) for c in nb.get("cells", []))
        except Exception:
            pass
    chunk = text[offset:offset + max_chars]
    return {"path": rel, "size": len(text), "offset": offset, "content": chunk,
            "truncated": offset + max_chars < len(text)}
