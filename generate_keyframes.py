#!/usr/bin/env python3
"""
generate_keyframes.py — generate N still keyframe candidates per scene
=======================================================================
Converts each scene's video prompt to a still-image prompt, then generates
N candidates via fal.ai FLUX. You review them and pick the best one before
animating with Seedance 2.0.

Workflow:
  1. python generate_keyframes.py --scene S001P001 --dry-run   # check cost
  2. python generate_keyframes.py --scene S001P001             # generate 4 stills
  3. python generate_keyframes.py --review S001P001            # open in image viewer
  4. python generate_keyframes.py --select S001P001 2          # promote candidate 2
  5. python generate_hijra.py --csv prompts/hijra_prompts.csv --only S001P001

Usage:
  python generate_keyframes.py --scene S001P001
  python generate_keyframes.py --scenes S001P001,S001P002,S015P003
  python generate_keyframes.py --pilot                    # first 10 scenes
  python generate_keyframes.py --all                      # all 70 (asks confirm)
  python generate_keyframes.py --review S001P001
  python generate_keyframes.py --select S001P001 3             # pick candidate 3
  python generate_keyframes.py --dry-run --all            # cost estimate
"""

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import fal_client
    import httpx
    from dotenv import load_dotenv
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
except ImportError:
    print("Run: source venv/bin/activate")
    sys.exit(1)

load_dotenv()
console = Console()

from pipeline.models import IMG_MODELS  # noqa: E402
from pipeline.paths import keyframe_candidates_dir, keyframe_path  # noqa: E402

EXPORTS_KF = Path("exports/keyframes")


def save_keyframe_export(scene_id: str, scene_ar: str, model_key: str,
                          prompt: str, negative: str,
                          n_requested: int, saved_paths: list[Path]) -> Path:
    spec = IMG_MODELS[model_key]
    seq_id = scene_id.split("P")[0]
    ts = time.strftime("%Y%m%d_%H%M%S")
    import json as _json
    record = {
        "version": 1,
        "type": "keyframe_batch",
        "scene_id": scene_id,
        "seq_id": seq_id,
        "scene_ar": scene_ar,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model_key": model_key,
        "model_label": spec.get("label", model_key),
        "n_requested": n_requested,
        "n_saved": len(saved_paths),
        "prompt": prompt,
        "negative_prompt": negative,
        "cost_usd": round(spec["cost"] * len(saved_paths), 4),
        "candidates": [str(p) for p in saved_paths],
    }
    out_dir = EXPORTS_KF / seq_id
    out_dir.mkdir(parents=True, exist_ok=True)
    jpath = out_dir / f"{scene_id}_{model_key}_{ts}.json"
    jpath.write_text(_json.dumps(record, indent=2, ensure_ascii=False))
    return jpath

# flux-ultra not in the shared registry (dashboard doesn't expose it); add locally
IMG_MODELS = {
    **IMG_MODELS,
    "flux-ultra": {
        "label":    "FLUX 1.1 Pro Ultra  ($0.060/img, 4MP)",
        "endpoint": "fal-ai/flux-pro/v1.1-ultra",
        "cost":     0.060,
        "params":   {"aspect_ratio": "16:9", "safety_tolerance": "6"},
    },
}

CSV_DEFAULT   = "prompts/hijra_prompts.csv"
N_CANDIDATES  = 4    # images per scene


# ---------------------------------------------------------------------------
# Prompt conversion: video prompt → still image prompt
# ---------------------------------------------------------------------------

# Patterns to strip (camera instructions — irrelevant for stills)
_CAMERA_RE = re.compile(
    r"Camera:\s*[^.!?]+[.!?]?",
    re.IGNORECASE,
)
_MOTION_PHRASES = re.compile(
    r"\b(slow pan|slow dolly|tracking shot|dolly in|dolly out|"
    r"pan across|tilt up|tilt down|crane up|crane down|aerial drift|"
    r"time.lapse|long hold|push.in|pull.back|orbit|handheld|"
    r"continuous POV|steady POV|locked.off)\b[^,.]*[,.]?",
    re.IGNORECASE,
)
# Add these at the end of every still prompt
_STILL_SUFFIX = (
    "Dramatic composition, cinematic still frame, sharp focus, "
    "no motion blur, high detail, photorealistic."
)

# For respect-locked POV scenes: replace "first-person POV" framing with
# a note about the implied perspective — the image shows the environment
# the unseen protagonist sees, not a face.
_POV_REPHRASE_RE = re.compile(
    r"[Ff]irst.person POV[\s:]*[^.]*[.]?",
    re.IGNORECASE,
)


def video_to_still_prompt(video_prompt: str, respect_lock: str = "no") -> str:
    p = video_prompt
    # Remove camera motion instructions
    p = _CAMERA_RE.sub("", p)
    p = _MOTION_PHRASES.sub("", p)
    # POV scenes: rephrase as environment shot
    if _POV_REPHRASE_RE.search(p):
        p = _POV_REPHRASE_RE.sub(
            "Subjective point-of-view composition showing the environment "
            "as seen through the eyes of an unseen protagonist, no visible person, ",
            p,
        )
    # Clean up
    p = re.sub(r"\s{2,}", " ", p).strip().rstrip(",").strip()
    if not p.endswith("."):
        p += "."
    return p + " " + _STILL_SUFFIX


# ---------------------------------------------------------------------------
# fal.ai generation
# ---------------------------------------------------------------------------

def generate_images(prompt: str, negative: str, model_key: str,
                    n: int = N_CANDIDATES) -> list[str]:
    """Return list of image URLs. Raises on failure."""
    spec = IMG_MODELS[model_key]
    args = {
        "prompt":     prompt,
        "num_images": n,
        **spec["params"],
    }
    if negative:
        args["negative_prompt"] = negative

    result = fal_client.subscribe(spec["endpoint"], arguments=args)
    return [img["url"] for img in result.get("images", [])]


def download_image(url: str, dest: Path) -> bool:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(httpx.get(url, timeout=60).content)
        return True
    except Exception as e:
        console.print(f"    [red]Download failed:[/red] {e}")
        return False


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------

def load_csv(csv_path: str) -> list[dict]:
    with open(csv_path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def update_csv_image_path(csv_path: str, scene_id: str, image_path: str):
    rows = load_csv(csv_path)
    fieldnames = list(rows[0].keys())
    for r in rows:
        if r["id"] == scene_id:
            r["image_path"] = image_path
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------------------
# Core actions
# ---------------------------------------------------------------------------

def generate_scene(row: dict, model_key: str, n: int, dry_run: bool) -> bool:
    scene_id = row["id"]
    cost = IMG_MODELS[model_key]["cost"] * n
    still_prompt = video_to_still_prompt(
        row.get("prompt", ""), row.get("respect_lock", "no")
    )
    negative = row.get("negative_prompt", "")

    console.print(f"\n[bold cyan]{scene_id}[/bold cyan] {row.get('scene_ar','')[:40]}")
    console.print(f"  [dim]{still_prompt[:100]}…[/dim]")
    console.print(f"  model: [cyan]{model_key}[/cyan]  {n} images  ~[yellow]${cost:.3f}[/yellow]")

    if dry_run:
        return True

    out_dir = keyframe_candidates_dir(scene_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        urls = generate_images(still_prompt, negative, model_key, n)
    except Exception as e:
        console.print(f"  [red]Generation failed:[/red] {e}")
        return False

    saved = 0
    for i, url in enumerate(urls, 1):
        dest = out_dir / f"{i:02d}.png"
        if download_image(url, dest):
            saved += 1
            console.print(f"  [green]↓[/green] candidate {i:02d} → {dest}")

    if saved > 0:
        saved_paths = sorted(out_dir.glob("*.png"))[:saved]
        jpath = save_keyframe_export(
            scene_id, row.get("scene_ar", ""),
            model_key, still_prompt, negative,
            n, saved_paths,
        )
        console.print(
            f"  [bold green]{saved} candidates saved.[/bold green]  "
            f"Metadata → [dim]{jpath}[/dim]\n"
            f"  Review: [dim]python generate_keyframes.py --review {scene_id}[/dim]"
        )
    return saved > 0


def review_scene(scene_id: str):
    """Open the candidates folder in the system image viewer."""
    d = keyframe_candidates_dir(scene_id)
    if not d.exists() or not list(d.glob("*.png")):
        console.print(f"[red]No candidates found in {d}/[/red]")
        return

    files = sorted(d.glob("*.png"))
    console.print(f"\n[bold]Scene {scene_id} — {len(files)} candidates:[/bold]")
    for f in files:
        console.print(f"  {f.name}  ({f.stat().st_size // 1024} KB)")

    # Try viewers in order
    for viewer in ["eog", "feh", "xdg-open", "gimp"]:
        if shutil.which(viewer):
            args = [viewer] + [str(f) for f in files]
            subprocess.Popen(args)
            console.print(f"[dim]Opened with {viewer}[/dim]")
            return
    console.print(f"[yellow]No image viewer found. Open manually:[/yellow] {d}/")


def select_candidate(scene_id: str, candidate_num: int, csv_path: str):
    """Copy candidate N to keyframes/<seq_id>/<scene_id>.png and update CSV."""
    src = keyframe_candidates_dir(scene_id) / f"{candidate_num:02d}.png"
    dst = keyframe_path(scene_id)

    if not src.exists():
        console.print(f"[red]Not found: {src}[/red]")
        return

    shutil.copy2(src, dst)
    update_csv_image_path(csv_path, scene_id, str(dst))
    console.print(f"[green]✓[/green] {src.name} → {dst}")
    console.print(f"[green]✓[/green] CSV updated: image_path = {dst}")
    console.print(f"\nReady to animate:")
    console.print(f"  [dim]python generate_hijra.py --csv {csv_path} --only {scene_id}[/dim]")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--scene",      help="Single plan id, e.g. S001P001")
    ap.add_argument("--scenes",     help="Comma-separated plan ids, e.g. S001P001,S001P002")
    ap.add_argument("--pilot",      action="store_true", help="First 10 scenes")
    ap.add_argument("--all",        action="store_true", help="All 70 scenes")
    ap.add_argument("--model",      default="flux-schnell",
                    choices=list(IMG_MODELS.keys()), help="Image model (default: flux-schnell)")
    ap.add_argument("--candidates", type=int, default=N_CANDIDATES,
                    help=f"Images per scene (default: {N_CANDIDATES})")
    ap.add_argument("--review",     metavar="PLAN_ID", help="Open candidates in image viewer")
    ap.add_argument("--select",     nargs=2, metavar=("PLAN_ID", "N"),
                    help="Promote candidate N to final keyframe and update CSV")
    ap.add_argument("--csv",        default=CSV_DEFAULT)
    ap.add_argument("--dry-run",    action="store_true")
    args = ap.parse_args()

    # ---- Review / Select (no FAL_KEY needed) --------------------------------
    if args.review:
        review_scene(args.review)
        return
    if args.select:
        select_candidate(args.select[0], int(args.select[1]), args.csv)
        return

    # ---- FAL_KEY check -------------------------------------------------------
    fal_key = os.getenv("FAL_KEY", "")
    if not fal_key or fal_key.startswith("your_"):
        console.print("[red bold]FAL_KEY not set in .env[/red bold]")
        sys.exit(1)
    os.environ["FAL_KEY"] = fal_key

    # ---- Build scene list ---------------------------------------------------
    rows = load_csv(args.csv)
    if args.scene:
        rows = [r for r in rows if r["id"] == args.scene]
    elif args.scenes:
        wanted = {s.strip() for s in args.scenes.split(",")}
        rows = [r for r in rows if r["id"] in wanted]
    elif args.pilot:
        rows = rows[:10]
    elif args.all:
        pass   # all rows
    else:
        console.print("[yellow]No scene selection. Use --scene, --scenes, --pilot, or --all.[/yellow]")
        ap.print_help()
        return

    # ---- Cost preview -------------------------------------------------------
    n   = args.candidates
    cps = IMG_MODELS[args.model]["cost"]
    total_cost  = round(cps * n * len(rows), 3)
    already_done = sum(
        1 for r in rows
        if (keyframe_candidates_dir(r["id"]) / f"{n:02d}.png").exists()
    )

    console.print(Panel(
        f"[bold]Keyframe generation plan[/bold]\n"
        f"Scenes:     {len(rows)}\n"
        f"Model:      [cyan]{args.model}[/cyan]  ({IMG_MODELS[args.model].get('label', args.model)})\n"
        f"Candidates: {n} per scene\n"
        f"Est. cost:  [yellow]${total_cost:.3f}[/yellow]\n"
        f"Already done: {already_done} scene(s)",
        expand=False
    ))

    # Model table
    t = Table(title="Available models")
    t.add_column("Key", style="cyan"); t.add_column("$/image"); t.add_column("Note")
    for k, v in IMG_MODELS.items():
        t.add_row(k, f"${v['cost']:.3f}", v.get("label", k))
    console.print(t)

    if args.dry_run:
        console.print("[green]Dry run complete.[/green]")
        return

    if len(rows) > 1:
        if input(f"\nGenerate {n} images × {len(rows)} scenes (~${total_cost:.3f})? [y/N]: ").lower() != "y":
            return

    # ---- Generate -----------------------------------------------------------
    ok = fail = 0
    t0 = time.time()
    for i, row in enumerate(rows, 1):
        scene_id = row["id"]
        # Skip if all candidates already exist
        existing = list(keyframe_candidates_dir(scene_id).glob("*.png"))
        if len(existing) >= n:
            console.print(f"\n[dim]{scene_id} — {len(existing)} candidates already exist, skipping.[/dim]")
            ok += 1
            continue
        console.print(f"\n[{i}/{len(rows)}]", end=" ")
        if generate_scene(row, args.model, n, dry_run=False):
            ok += 1
        else:
            fail += 1
        # Polite delay between scenes
        if i < len(rows):
            time.sleep(1)

    elapsed = round(time.time() - t0)
    spent   = round(cps * n * ok, 3)
    console.print(f"\n[bold]Done.[/bold] {ok} scenes / {fail} failed  "
                  f"({elapsed}s)  spent ≈ ${spent:.3f}")
    console.print(
        "\nNext steps:\n"
        "  python generate_keyframes.py --review <scene_id>\n"
        "  python generate_keyframes.py --select <scene_id> <1-4>\n"
        "  python generate_hijra.py --csv prompts/hijra_prompts.csv --only <scene_id>"
    )


if __name__ == "__main__":
    main()
