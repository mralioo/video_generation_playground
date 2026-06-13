#!/usr/bin/env python3
"""
build_refs.py — prep, upload, and inject curated references
============================================================
Works with the refs/ folder convention from REFS_GUIDE.md.

  --prep     validate images (size, warn on likely text/watermark need),
             trim & normalize videos to <=10s 720p, strip audio
  --upload   upload prepped assets to fal storage, cache URLs in refs_index.json
  --inject   resolve per-scene refs from refs_map.csv and write them into the
             ref_urls column of hijra_prompts.csv (pipe-separated)

Typical run:
  python build_refs.py --prep --upload
  python build_refs.py --inject --csv hijra_prompts.csv --map refs_map.csv
"""

import argparse
import csv
import hashlib
import os
import sys
from pathlib import Path as _Path
sys.path.insert(0, str(_Path(__file__).parent.parent))
try:
    from dotenv import load_dotenv
    load_dotenv(_Path(__file__).parent.parent / ".env")
except ImportError:
    pass
# Also honour FAL_KEY already in environment (export FAL_KEY=... also works)
import json
import subprocess
import sys
from pathlib import Path

REFS_DIR = Path("refs")
PREPPED_DIR = Path("refs_prepped")
INDEX_FILE = Path("refs_index.json")

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VID_EXT = {".mp4", ".mov", ".webm", ".mkv"}

MAX_IMAGES_PER_SCENE = 9
MAX_VIDEOS_PER_SCENE = 3
MAX_VIDEO_SECONDS = 10


def sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def load_index() -> dict:
    return json.loads(INDEX_FILE.read_text()) if INDEX_FILE.exists() else {}


def save_index(idx: dict):
    INDEX_FILE.write_text(json.dumps(idx, indent=2))


# ---------------------------------------------------------------- prep ----
def video_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def image_size(path: Path) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    try:
        w, h = out.stdout.strip().split(",")[:2]
        return int(w), int(h)
    except Exception:
        return 0, 0


def prep():
    if not REFS_DIR.exists():
        print(f"No {REFS_DIR}/ folder found. Create it per REFS_GUIDE.md first.")
        sys.exit(1)

    n_img = n_vid = n_warn = 0
    for src in sorted(REFS_DIR.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(REFS_DIR)
        dst = PREPPED_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower()

        if ext in IMG_EXT:
            w, h = image_size(src)
            if min(w, h) < 720:
                print(f"  ⚠ LOW-RES ({w}x{h}) — consider replacing: {rel}")
                n_warn += 1
            if not dst.exists():
                # normalize to max 1920 on long edge, keep aspect
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", str(src),
                     "-vf", "scale='min(1920,iw)':-2", str(dst)], check=True)
            n_img += 1

        elif ext in VID_EXT:
            dur = video_duration(src)
            out = dst.with_suffix(".mp4")
            if not out.exists():
                cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
                if dur > MAX_VIDEO_SECONDS:
                    cmd += ["-t", str(MAX_VIDEO_SECONDS)]
                    print(f"  ✂ trimming {rel} ({dur:.1f}s → {MAX_VIDEO_SECONDS}s)")
                cmd += ["-vf", "scale='min(1280,iw)':-2",
                        "-an",                       # strip audio
                        "-c:v", "libx264", "-crf", "20", "-preset", "fast",
                        str(out)]
                subprocess.run(cmd, check=True)
            n_vid += 1

    print(f"\nPrep done → {PREPPED_DIR}/  ({n_img} images, {n_vid} videos, {n_warn} warnings)")
    print("Manual check still required: open the folder and verify NO text/watermarks,")
    print("and no depiction of protected figures in any reference.")


# -------------------------------------------------------------- upload ----
def upload():
    try:
        import fal_client
    except ImportError:
        print("pip install fal-client")
        sys.exit(1)

    if not PREPPED_DIR.exists():
        print("Run --prep first.")
        sys.exit(1)

    idx = load_index()
    n_new = n_cached = 0
    for f in sorted(PREPPED_DIR.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in IMG_EXT | {".mp4"}:
            continue
        key = str(f.relative_to(PREPPED_DIR))
        digest = sha1(f)
        if idx.get(key, {}).get("sha1") == digest:
            n_cached += 1
            continue
        url = fal_client.upload_file(str(f))
        kind = "video" if f.suffix.lower() == ".mp4" else "image"
        idx[key] = {"url": url, "sha1": digest, "kind": kind}
        n_new += 1
        print(f"  ↑ {key}")
    save_index(idx)
    print(f"\nUpload done. {n_new} uploaded, {n_cached} cached → {INDEX_FILE}")


# -------------------------------------------------------------- inject ----
def resolve_scene_refs(categories: list[str], idx: dict) -> tuple[list, list]:
    """Round-robin across categories so each contributes evenly."""
    buckets_img, buckets_vid = [], []
    for cat in categories:
        cat = cat.strip()
        imgs = [v["url"] for k, v in sorted(idx.items())
                if k.startswith(cat + "/") and v["kind"] == "image"]
        vids = [v["url"] for k, v in sorted(idx.items())
                if k.startswith(cat + "/") and v["kind"] == "video"]
        if imgs: buckets_img.append(imgs)
        if vids: buckets_vid.append(vids)

    def round_robin(buckets, limit):
        out, i = [], 0
        while len(out) < limit and any(buckets):
            for b in buckets:
                if i < len(b) and len(out) < limit:
                    out.append(b[i])
            i += 1
            if i > 20:
                break
        return out

    return (round_robin(buckets_img, MAX_IMAGES_PER_SCENE),
            round_robin(buckets_vid, MAX_VIDEOS_PER_SCENE))


def inject(csv_path: str, map_path: str):
    idx = load_index()
    if not idx:
        print("refs_index.json empty — run --upload first.")
        sys.exit(1)

    scene_cats = {}
    with open(map_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            scene_cats[row["scene_id"].zfill(3)] = row["categories"].split("|")

    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        fieldnames = rows[0].keys()

    n = 0
    for row in rows:
        cats = scene_cats.get(row["id"].zfill(3))
        if not cats:
            continue
        imgs, vids = resolve_scene_refs(cats, idx)
        if imgs or vids:
            row["ref_urls"] = "|".join(imgs + vids)
            n += 1
            print(f"  {row['id']}: {len(imgs)} images + {len(vids)} videos")

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"\nInjected refs into {n} scenes → {csv_path}")


# ----------------------------------------------------------------- cli ----
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", action="store_true")
    ap.add_argument("--upload", action="store_true")
    ap.add_argument("--inject", action="store_true")
    ap.add_argument("--csv", default="hijra_prompts.csv")
    ap.add_argument("--map", default="refs_map.csv")
    args = ap.parse_args()

    if not any([args.prep, args.upload, args.inject]):
        ap.print_help()
        sys.exit(0)
    if args.prep:
        prep()
    if args.upload:
        upload()
    if args.inject:
        inject(args.csv, args.map)
