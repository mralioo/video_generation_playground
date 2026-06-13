"""
pipeline/fal_utils.py — shared fal.ai upload/download helpers.
"""

from pathlib import Path

import fal_client
import httpx


def upload_local_or_url(path_or_url: str | None) -> str | None:
    """
    Upload a local file to fal CDN and return the CDN URL.
    If path_or_url is already an http URL, pass it through unchanged.
    Returns None if the input is empty or the local file doesn't exist.
    """
    if not path_or_url:
        return None
    s = str(path_or_url).strip()
    if s.startswith("http"):
        return s
    p = Path(s)
    if not p.exists():
        return None
    return fal_client.upload_file(str(p))


def download_to(url: str, dest: Path, timeout: int = 300) -> None:
    """Download a URL to a local file, creating parent directories as needed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(httpx.get(url, timeout=timeout).content)
