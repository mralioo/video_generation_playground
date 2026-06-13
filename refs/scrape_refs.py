#!/usr/bin/env python3
"""
scrape_refs.py — download curated reference images from Wikimedia Commons.

Fills the missing ref categories using the free MediaWiki API (no key needed).
After this runs, use build_refs.py --prep --upload to process + upload.

Usage:
  python refs/scrape_refs.py            # download all missing categories
  python refs/scrape_refs.py --dry-run  # show what would be downloaded
  python refs/scrape_refs.py --cat env_mountain_cave  # single category
"""

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REFS_DIR = Path(__file__).parent

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}

COMMONS_API = "https://commons.wikimedia.org/w/api.php"

# --- category definitions ---------------------------------------------------
# Each entry: target_folder → list of (Commons_category, max_files, skip_keywords)
# skip_keywords: lowercase strings — any file whose name contains one is skipped
# (used to avoid miniatures showing the Prophet ﷺ and companions)

SCRAPE_PLAN = {
    "env_mountain_cave": [
        ("Jabal_al-Nour",    5, ["miniature", "siyer", "nebi", "prophet", "abu"]),
        ("Jabal_Thawr",      4, ["miniature", "siyer", "nebi", "prophet", "abu"]),
        ("Hira_Cave",        3, ["miniature", "siyer", "nebi", "prophet", "abu"]),
    ],
    "mecca_streets": [
        ("Al-'Ula",          5, ["tourist", "visitors"]),
        ("At-Turaif",        3, []),
    ],
    "costume_arab": [
        ("Traditional_clothing_of_Saudi_Arabia", 5, []),
        ("Bedouin_people",                       3, []),
    ],
    "costume_abyssinian": [
        ("Kingdom_of_Aksum",  3, []),
        ("Aksumite_Empire",   3, []),
    ],
    "tents_bedouin": [
        ("Bedouin_tents",    4, []),
        ("Bedouin_culture",  3, []),
    ],
    "night_moonlight": [
        ("Night_sky_in_the_desert", 3, []),
        ("Moonlight",               3, []),
    ],
    "animals": [
        ("Dromedary",        5, []),
        ("Camel_caravans",   3, []),
    ],
    "kaaba_plaza": [],   # already populated from assets/; add historic subcategories if needed
    "env_desert": [],    # already populated from assets/
}

# minimum short-edge resolution to accept (pixels)
MIN_RES = 720


def commons_api(**params) -> dict:
    params["format"] = "json"
    params["action"] = params.get("action", "query")
    url = COMMONS_API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "hijra-ref-scraper/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = 5 * (2 ** attempt)
                print(f"    rate-limited, waiting {wait}s …")
                time.sleep(wait)
            else:
                raise
    raise RuntimeError("Commons API still rate-limited after retries")


def list_category_files(category: str, limit: int = 30) -> list[str]:
    """Return list of File: titles in a Commons category."""
    titles = []
    cont = {}
    while len(titles) < limit:
        params = {
            "list": "categorymembers",
            "cmtitle": f"Category:{category}",
            "cmtype": "file",
            "cmlimit": min(limit - len(titles), 30),
            **cont,
        }
        data = commons_api(**params)
        members = data.get("query", {}).get("categorymembers", [])
        titles += [m["title"] for m in members]
        cont_token = data.get("continue", {})
        if not cont_token:
            break
        cont = cont_token
        time.sleep(0.3)
    return titles[:limit]


def get_image_info(titles: list[str]) -> list[dict]:
    """Batch-fetch thumbnail URLs (1920px wide) for a list of File: titles.
    Using iiurlwidth avoids rate-limiting on full-res downloads per Wikimedia guidance."""
    if not titles:
        return []
    pipe_titles = "|".join(titles[:20])
    data = commons_api(
        prop="imageinfo",
        titles=pipe_titles,
        iiprop="url|size|thumburl",
        iiurlwidth=1920,
    )
    results = []
    for page in data.get("query", {}).get("pages", {}).values():
        ii = page.get("imageinfo", [{}])[0]
        # prefer thumbnail URL, fall back to full URL
        dl_url = ii.get("thumburl") or ii.get("url")
        if dl_url:
            results.append({
                "title": page.get("title", ""),
                "url":   dl_url,
                "w":     ii.get("width", 0),
                "h":     ii.get("height", 0),
            })
    return results


def should_skip(title: str, skip_kw: list[str]) -> bool:
    t = title.lower()
    if not any(t.endswith(ext) for ext in IMG_EXT):
        return True
    return any(kw in t for kw in skip_kw)


def download_file(url: str, dest: Path) -> bool:
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "hijra-ref-scraper/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                dest.write_bytes(r.read())
            return True
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = 8 * (2 ** attempt)
                print(f"    rate-limited on download, waiting {wait}s …")
                time.sleep(wait)
            else:
                print(f"    ✗ HTTP {e.code}: {url[:80]}")
                return False
        except Exception as e:
            print(f"    ✗ {e}")
            return False
    return False


def scrape_category(folder: str, plan: list, existing: int,
                    target: int = 7, dry_run: bool = False) -> int:
    dest_dir = REFS_DIR / folder
    dest_dir.mkdir(parents=True, exist_ok=True)

    needed = max(0, target - existing)
    if needed == 0:
        print(f"  {folder}: {existing} files — already full, skipping.")
        return 0

    print(f"\n  {folder}: need {needed} more (have {existing}/{target})")
    downloaded = 0

    for category, limit, skip_kw in plan:
        if downloaded >= needed:
            break
        print(f"    Commons:{category} …")
        try:
            file_titles = list_category_files(category, limit=limit * 3)
        except Exception as e:
            print(f"    ✗ API error: {e}")
            continue

        # filter
        file_titles = [t for t in file_titles if not should_skip(t, skip_kw)]

        # get image info in batches of 20
        infos = []
        for i in range(0, len(file_titles), 20):
            infos += get_image_info(file_titles[i:i + 20])
            time.sleep(1.0)

        # filter resolution
        infos = [i for i in infos if min(i["w"], i["h"]) >= MIN_RES]

        for info in infos:
            if downloaded >= needed:
                break
            ext = Path(urllib.parse.urlparse(info["url"]).path).suffix.lower()
            if ext not in IMG_EXT:
                continue
            fname = f"{folder}_{downloaded + existing:03d}{ext}"
            dest = dest_dir / fname
            if dest.exists():
                downloaded += 1
                continue
            if dry_run:
                print(f"    [dry] would download {info['w']}x{info['h']} → {fname}")
                downloaded += 1
            else:
                print(f"    ↓ {info['w']}x{info['h']} → {fname}")
                if download_file(info["url"], dest):
                    downloaded += 1
                    time.sleep(2.0)   # be polite to Wikimedia servers

    return downloaded


def count_existing(folder: str) -> int:
    d = REFS_DIR / folder
    if not d.exists():
        return 0
    return sum(1 for f in d.iterdir() if f.suffix.lower() in IMG_EXT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="Show plan without downloading")
    ap.add_argument("--cat", default=None, help="Run only this category")
    args = ap.parse_args()

    targets = {
        "env_mountain_cave": 7,
        "mecca_streets":     6,
        "costume_arab":      6,
        "costume_abyssinian": 4,
        "tents_bedouin":     4,
        "night_moonlight":   4,
        "animals":           5,
        "kaaba_plaza":       6,
        "env_desert":        7,
    }

    cats = [args.cat] if args.cat else list(SCRAPE_PLAN.keys())
    total = 0
    for cat in cats:
        if cat not in SCRAPE_PLAN:
            print(f"Unknown category: {cat}")
            continue
        plan = SCRAPE_PLAN[cat]
        existing = count_existing(cat)
        if not plan:
            print(f"  {cat}: {existing} files (no scrape plan — manual only)")
            continue
        n = scrape_category(cat, plan, existing,
                            target=targets.get(cat, 6),
                            dry_run=args.dry_run)
        total += n

    print(f"\n{'[DRY RUN] ' if args.dry_run else ''}Done — {total} files downloaded.")
    print("\nNext steps:")
    print("  1. Check refs/ folders — discard any file with text/watermarks/modern objects")
    print("  2. Add motion videos manually (see REFS_SOURCES.md motion/ section)")
    print("  3. Run: python refs/build_refs.py --prep --upload")
    print("  4. Run: python refs/build_refs.py --inject --csv hijra_prompts.csv --map refs/refs_map.csv")


if __name__ == "__main__":
    main()
