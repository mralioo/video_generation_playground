#!/usr/bin/env python3
"""
Hijra Video Generator — fal.ai
==============================
Reads hijra_prompts.csv and generates all scene clips via fal.ai.

Key features beyond the base pipeline:
  - respect_lock enforcement: locked scenes REQUIRE an approved keyframe
    (image-to-video only) — the script refuses to run them as text-to-video.
  - Seedance 2.0 reference-to-video support: pass curated reference
    images/videos per scene via the ref_urls CSV column or --global-refs.
  - negative_prompt passthrough for models that support it (Kling, Veo);
    silently dropped for Seedance (which doesn't use negative prompts).
  - Cost preview + confirmation, pilot mode, JSONL logging, retries.

Usage:
  export FAL_KEY=...
  python generate_hijra.py --csv hijra_prompts.csv --dry-run
  python generate_hijra.py --csv hijra_prompts.csv --pilot
  python generate_hijra.py --csv hijra_prompts.csv
  python generate_hijra.py --csv hijra_prompts.csv --only 058,060,061
  python generate_hijra.py --csv hijra_prompts.csv --global-refs refs.txt
"""

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import fal_client
    import httpx
except ImportError:
    print("pip install fal-client httpx")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Model registry — UPDATE ENDPOINT IDS at https://fal.ai/models before a run
# ---------------------------------------------------------------------------
MODELS = {
    "seedance-v1.5-fast": {
        "endpoint_i2v": "bytedance/seedance-1.5/fast/image-to-video",
        "endpoint_t2v": "bytedance/seedance-1.5/fast/text-to-video",
        "cost_per_sec": 0.022,
        "supports_negative": False,   # Seedance: phrase exclusions positively
        "supports_refs": False,
        "duration_type": int,
    },
    "seedance-v2-ref": {
        "endpoint_i2v": "bytedance/seedance-2.0/fast/image-to-video",
        "endpoint_ref": "bytedance/seedance-2.0/fast/reference-to-video",
        "endpoint_t2v": "bytedance/seedance-2.0/fast/text-to-video",
        "cost_per_sec": 0.242,
        "supports_negative": False,
        "supports_refs": True,        # up to 9 image_urls + 3 video_urls
        "duration_type": str,
    },
    "kling-fast": {
        "endpoint_i2v": "fal-ai/kling-video/v2.6/pro/image-to-video",
        "endpoint_t2v": "fal-ai/kling-video/v2.6/pro/text-to-video",
        "cost_per_sec": 0.112,
        "supports_negative": True,
        "supports_refs": False,
        "duration_type": str,
    },
    "veo-3.1": {
        "endpoint_i2v": "fal-ai/veo3.1/image-to-video",
        "endpoint_t2v": "fal-ai/veo3.1/text-to-video",
        "cost_per_sec": 0.030,
        "supports_negative": True,
        "supports_refs": False,
        "duration_type": str,
    },
}

OUT_DIR = Path("raw_clips")
LOG_DIR = Path("logs")


# ---------------------------------------------------------------------------
def upload_if_local(path_or_url: str) -> str | None:
    """Upload a local file to fal storage; pass URLs through."""
    if not path_or_url:
        return None
    if path_or_url.startswith("http"):
        return path_or_url
    p = Path(path_or_url)
    if not p.exists():
        return None
    return fal_client.upload_file(str(p))


def load_global_refs(path: str | None) -> dict:
    """
    Optional refs.txt: lines of `image: <url-or-path>` / `video: <url-or-path>`.
    These curated resources are attached to EVERY seedance-v2-ref scene.
    """
    refs = {"image_urls": [], "video_urls": []}
    if not path or not Path(path).exists():
        return refs
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith("image:"):
            u = upload_if_local(line.split(":", 1)[1].strip())
            if u: refs["image_urls"].append(u)
        elif line.startswith("video:"):
            u = upload_if_local(line.split(":", 1)[1].strip())
            if u: refs["video_urls"].append(u)
    return refs


def generate_scene(row: dict, global_refs: dict, retries: int = 2) -> dict:
    model_key = row["model"].strip()
    spec = MODELS.get(model_key)
    if not spec:
        return {"success": False, "id": row["id"], "error": f"unknown model {model_key}"}

    duration = spec["duration_type"](int(row.get("duration", 8)))
    keyframe_url = upload_if_local(row.get("image_path", "").strip())
    respect_locked = row.get("respect_lock", "no").strip().lower() == "yes"

    # ---- RESPECT LOCK ENFORCEMENT -----------------------------------------
    if respect_locked and not keyframe_url:
        return {
            "success": False, "id": row["id"],
            "error": "RESPECT_LOCK: scene requires an approved keyframe "
                     "(image-to-video). Generate + review the still first. "
                     "Refusing text-to-video for this scene.",
        }

    # ---- Build arguments ----------------------------------------------------
    args = {"prompt": row["prompt"].strip(), "duration": duration}

    neg = row.get("negative_prompt", "").strip()
    if neg and spec["supports_negative"]:
        args["negative_prompt"] = neg
    # Seedance: no negative prompts — exclusions are already phrased
    # positively inside the prompt and guaranteed by the approved keyframe.

    # Per-scene refs (CSV ref_urls: "url1|url2") + global curated refs
    use_ref_endpoint = False
    if spec["supports_refs"]:
        image_urls, video_urls = [], []
        for u in (row.get("ref_urls", "") or "").split("|"):
            u = upload_if_local(u.strip())
            if not u:
                continue
            (video_urls if u.lower().split("?")[0].endswith((".mp4", ".mov", ".webm"))
             else image_urls).append(u)
        image_urls = (image_urls + global_refs["image_urls"])[:9]
        video_urls = (video_urls + global_refs["video_urls"])[:3]
        if keyframe_url:
            image_urls = ([keyframe_url] + image_urls)[:9]
        if image_urls or video_urls:
            use_ref_endpoint = True
            args["image_urls"] = image_urls
            if video_urls:
                args["video_urls"] = video_urls
            args["resolution"] = "720p"
            args["aspect_ratio"] = "16:9"
            args["generate_audio"] = False
            # Tag references in the prompt if not already tagged
            if "@Image1" not in args["prompt"] and image_urls:
                args["prompt"] += " @Image1 defines the visual style, lighting and environment."
            if "@Video1" not in args["prompt"] and video_urls:
                args["prompt"] += " @Video1 defines the camera movement and pacing."

    # ---- Pick endpoint ------------------------------------------------------
    if use_ref_endpoint:
        endpoint = spec["endpoint_ref"]
    elif keyframe_url:
        endpoint = spec["endpoint_i2v"]
        args["image_url"] = keyframe_url
    else:
        endpoint = spec["endpoint_t2v"]

    # ---- Generate with retries ---------------------------------------------
    cost = round(spec["cost_per_sec"] * int(row.get("duration", 8)), 4)
    last_err = None
    for attempt in range(1, retries + 2):
        try:
            result = fal_client.subscribe(endpoint, arguments=args)
            video_url = result["video"]["url"]
            sub = "hero" if row.get("priority", "").strip() == "hero" else "broll"
            out_path = OUT_DIR / sub / f"{row['id']}.mp4"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "wb") as f:
                f.write(httpx.get(video_url, timeout=300).content)
            return {"success": True, "id": row["id"], "endpoint": endpoint,
                    "local_path": str(out_path), "url": video_url,
                    "cost_usd": cost, "attempt": attempt}
        except Exception as e:
            last_err = str(e)
            time.sleep(5 * attempt)

    return {"success": False, "id": row["id"], "endpoint": endpoint,
            "error": last_err, "cost_usd": 0}


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="hijra_prompts.csv")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pilot", action="store_true", help="first 10 scenes only")
    ap.add_argument("--only", help="comma-separated scene ids, e.g. 058,060")
    ap.add_argument("--global-refs", help="refs.txt with curated image:/video: lines")
    args = ap.parse_args()

    if not os.getenv("FAL_KEY") and not args.dry_run:
        print("Set FAL_KEY first: export FAL_KEY=...")
        sys.exit(1)

    with open(args.csv, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if args.only:
        wanted = {x.strip().zfill(3) for x in args.only.split(",")}
        rows = [r for r in rows if r["id"].zfill(3) in wanted]
    if args.pilot:
        rows = rows[:10]

    # Cost preview
    total = 0.0
    locked_missing = []
    for r in rows:
        spec = MODELS.get(r["model"].strip())
        if spec:
            total += spec["cost_per_sec"] * int(r.get("duration", 8))
        if r.get("respect_lock", "").strip().lower() == "yes":
            kp = r.get("image_path", "").strip()
            if not kp or (not kp.startswith("http") and not Path(kp).exists()):
                locked_missing.append(r["id"])

    print(f"\nScenes: {len(rows)}   Estimated cost: ${total:.2f}")
    if locked_missing:
        print(f"\n⚠ RESPECT-LOCKED scenes missing approved keyframes "
              f"({len(locked_missing)}): {', '.join(locked_missing)}")
        print("  These will be SKIPPED until keyframes exist at the CSV paths.")
    if args.dry_run:
        return

    if input(f"\nProceed? [y/N]: ").lower() != "y":
        return

    global_refs = load_global_refs(args.global_refs)
    LOG_DIR.mkdir(exist_ok=True)
    log_path = LOG_DIR / f"hijra_{datetime.now():%Y%m%d_%H%M%S}.jsonl"

    ok = fail = 0
    spent = 0.0
    for i, row in enumerate(rows, 1):
        print(f"[{i}/{len(rows)}] {row['id']} {row.get('scene_ar','')[:40]} "
              f"({row['model']}) ...", end=" ", flush=True)
        res = generate_scene(row, global_refs)
        with open(log_path, "a") as lf:
            lf.write(json.dumps(res, ensure_ascii=False) + "\n")
        if res["success"]:
            ok += 1
            spent += res["cost_usd"]
            print(f"OK  ${res['cost_usd']}  → {res['local_path']}")
        else:
            fail += 1
            print(f"FAIL: {res['error'][:100]}")

    print(f"\nDone. {ok} ok / {fail} failed. Spent ≈ ${spent:.2f}. Log: {log_path}")


if __name__ == "__main__":
    main()
