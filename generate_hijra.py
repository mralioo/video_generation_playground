#!/usr/bin/env python3
"""
Hijra Video Generator — fal.ai
==============================
Reads hijra_prompts.csv and generates all scene clips via fal.ai.

Key features beyond the base pipeline:
  - I2V-only canonical pipeline (default): every scene REQUIRES an approved
    keyframe (image-to-video). Text-to-video is refused unless --allow-t2v is
    passed, and respect_lock=yes scenes NEVER allow t2v regardless.
    See pipeline/compliance.py (compass_artifact strategy doc §D).
  - Deterministic compliance gate: every prompt is scanned by
    pipeline.compliance.check_compliance() before generation; violations
    skip the scene (logged, batch continues).
  - Seedance 2.0 reference-to-video support: pass curated reference
    images/videos per scene via the ref_urls CSV column or --global-refs.
  - negative_prompt passthrough for models that support it (Kling, Veo);
    falls back to the model's default_negative_prompt if the CSV doesn't
    supply one (e.g. Kling's "blur, distort, and low quality").
  - Cost preview + confirmation, pilot mode, JSONL logging, retries.

Usage:
  export FAL_KEY=...
  python generate_hijra.py --csv hijra_prompts.csv --dry-run
  python generate_hijra.py --csv hijra_prompts.csv --pilot
  python generate_hijra.py --csv hijra_prompts.csv
  python generate_hijra.py --csv hijra_prompts.csv --only S015P002,S016P001
  python generate_hijra.py --csv hijra_prompts.csv --global-refs refs.txt
  python generate_hijra.py --csv hijra_prompts.csv --allow-t2v   # non-canonical testing only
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

from pipeline.compliance import (  # noqa: E402
    ComplianceError,
    assert_keyframe_required,
    check_compliance,
)
from pipeline.models import VIDEO_MODELS as MODELS  # noqa: E402
from pipeline.paths import raw_clips_dir  # noqa: E402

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


def generate_scene(row: dict, global_refs: dict, allow_t2v: bool = False, retries: int = 2) -> dict:
    model_key = row["model"].strip()
    spec = MODELS.get(model_key)
    if not spec:
        return {"success": False, "id": row["id"], "error": f"unknown model {model_key}"}

    duration = spec["duration_type"](int(row.get("duration", 8)))
    keyframe_url = upload_if_local(row.get("image_path", "").strip())
    respect_locked = row.get("respect_lock", "no").strip().lower() == "yes"
    prompt = row["prompt"].strip()

    # ---- RESPECT LOCK ENFORCEMENT (hard gate, never bypassable) -----------
    try:
        assert_keyframe_required(respect_locked, keyframe_url)
    except ComplianceError as e:
        return {"success": False, "id": row["id"], "error": str(e)}

    # ---- I2V-ONLY CANONICAL PIPELINE (default) -----------------------------
    # The only video entry point takes an image_url. Text-to-video is refused
    # unless --allow-t2v is passed (logged as non-canonical / testing only).
    if not keyframe_url and not allow_t2v:
        return {
            "success": False, "id": row["id"],
            "error": "I2V_ONLY: no approved keyframe and --allow-t2v not set. "
                     "Refusing text-to-video (canonical pipeline is "
                     "keyframe-first). Generate a keyframe first, or pass "
                     "--allow-t2v for non-canonical testing.",
        }

    # ---- COMPLIANCE GATE (deterministic, regardless of who wrote the prompt) -
    compliance = check_compliance(prompt, respect_locked)
    if not compliance.ok:
        return {
            "success": False, "id": row["id"],
            "error": f"COMPLIANCE: {'; '.join(compliance.violations)}",
        }

    # ---- Build arguments ----------------------------------------------------
    args = {"prompt": prompt, "duration": duration}

    neg = row.get("negative_prompt", "").strip() or (spec.get("default_negative_prompt") or "")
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

    # Model-specific extra parameters (e.g. resolution for Wan 2.2)
    if spec.get("extra_args"):
        args.update(spec["extra_args"])

    # ---- Generate with retries ---------------------------------------------
    cost = round(spec["cost_per_sec"] * int(row.get("duration", 8)), 4)
    last_err = None
    for attempt in range(1, retries + 2):
        try:
            result = fal_client.subscribe(endpoint, arguments=args)
            video_url = result["video"]["url"]
            out_dir = raw_clips_dir(row["id"])
            out_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = out_dir / f"{row['id']}_{model_key}_{ts}.mp4"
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
    ap.add_argument("--csv", default="prompts/hijra_prompts.csv")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pilot", action="store_true", help="first 10 scenes only")
    ap.add_argument("--only", help="comma-separated plan ids, e.g. S015P002,S016P001")
    ap.add_argument("--global-refs", help="refs.txt with curated image:/video: lines")
    ap.add_argument("--allow-t2v", action="store_true",
                    help="Allow text-to-video for non-respect_lock scenes missing a "
                         "keyframe (non-canonical, testing only)")
    args = ap.parse_args()

    if not os.getenv("FAL_KEY") and not args.dry_run:
        print("Set FAL_KEY first: export FAL_KEY=...")
        sys.exit(1)

    with open(args.csv, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        rows = [r for r in rows if r["id"] in wanted]
    if args.pilot:
        rows = rows[:10]

    # Cost preview
    total = 0.0
    locked_missing = []
    keyframe_missing = []
    for r in rows:
        spec = MODELS.get(r["model"].strip())
        if spec:
            total += spec["cost_per_sec"] * int(r.get("duration", 8))
        kp = r.get("image_path", "").strip()
        has_keyframe = bool(kp) and (kp.startswith("http") or Path(kp).exists())
        if r.get("respect_lock", "").strip().lower() == "yes" and not has_keyframe:
            locked_missing.append(r["id"])
        if not has_keyframe:
            keyframe_missing.append(r["id"])

    print(f"\nScenes: {len(rows)}   Estimated cost: ${total:.2f}")
    if locked_missing:
        print(f"\n⚠ RESPECT-LOCKED scenes missing approved keyframes "
              f"({len(locked_missing)}): {', '.join(locked_missing)}")
        print("  These will ALWAYS be SKIPPED until keyframes exist (never t2v).")
    if keyframe_missing and not args.allow_t2v:
        print(f"\n⚠ I2V-ONLY (default): {len(keyframe_missing)} scene(s) have no "
              f"keyframe and will be SKIPPED: {', '.join(keyframe_missing)}")
        print("  Generate keyframes first, or pass --allow-t2v for non-canonical testing.")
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
        res = generate_scene(row, global_refs, allow_t2v=args.allow_t2v)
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
