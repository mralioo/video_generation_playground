"""
pipeline/assets.py — load and format the visual asset catalog for AI prompt generation.

assets.csv columns: asset_id, type, name_en, name_ar, description, ref_categories, notes
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ASSETS_CSV = Path(__file__).parent / "assets.csv"
REFS_INDEX = Path(__file__).parent.parent / "refs_index.json"


def load_assets() -> list[dict]:
    with open(ASSETS_CSV, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def assets_by_type(asset_type: str) -> list[dict]:
    return [r for r in load_assets() if r["type"] == asset_type]


def assets_to_context_block() -> str:
    """Serialize catalog as structured text block for the OpenAI system prompt."""
    rows = load_assets()
    lines = ["VISUAL ASSET CATALOG — select asset_ids from this list only:"]
    cur_type: str | None = None
    for r in rows:
        if r["type"] != cur_type:
            cur_type = r["type"]
            lines.append(f"\n[{cur_type.upper()}S]")
        ref_note = f" | ref_categories: {r['ref_categories']}" if r["ref_categories"] else ""
        note = f" ({r['notes']})" if r["notes"] else ""
        lines.append(
            f"  {r['asset_id']} | {r['name_en']} ({r['name_ar']}) — {r['description']}"
            f"{ref_note}{note}"
        )
    return "\n".join(lines)


def get_ref_urls(asset_ids: list[str]) -> list[str]:
    """
    Resolve a list of asset_ids to CDN URLs by:
      1. Looking up each asset's ref_categories in assets.csv
      2. Matching category prefix against refs_index.json keys
      3. Returning all matched CDN URLs (deduplicated, order preserved)
    """
    if not REFS_INDEX.exists():
        return []
    index: dict[str, dict] = json.loads(REFS_INDEX.read_text(encoding="utf-8"))
    rows_by_id = {r["asset_id"]: r for r in load_assets()}

    seen: set[str] = set()
    urls: list[str] = []
    for aid in asset_ids:
        row = rows_by_id.get(aid, {})
        for cat in (row.get("ref_categories") or "").split("|"):
            cat = cat.strip()
            if not cat:
                continue
            for path, meta in index.items():
                if path.startswith(cat + "/") and "url" in meta:
                    u = meta["url"]
                    if u not in seen:
                        seen.add(u)
                        urls.append(u)
    return urls
