#!/usr/bin/env python3
"""
model_test.py — all-model comparison on Scene 008 (الكعبة ليلاً)
=================================================================
Runs the same safe scene (no people) on every model in VIDEO_MODELS
and saves outputs side by side so you can pick defaults.

Usage:
  python model_test.py                                     # text-to-video
  python model_test.py --keyframe keyframes/008.png        # image-to-video
  python model_test.py --models wan-v2.2,ltx-video-13b    # subset
  python model_test.py --dry-run                           # cost estimate only
  python model_test.py --play                              # auto-play when done

Expected cost (all 7 models, 8s each except Kling at 5s): ~$5.36
Budget subset (wan-v2.2 + ltx-video-13b): ~$0.51
"""

import argparse
import json
import os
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

from pipeline.models import VIDEO_MODELS  # noqa: E402

load_dotenv()
console = Console()

# ---------------------------------------------------------------------------
# Scene 008 — الكعبة ليلاً (safe: no people, no protected figures)
# ---------------------------------------------------------------------------
SCENE_PROMPT = (
    "Wide establishing shot of the Kaaba at night from a distance, "
    "surrounded by many stone idols under cold moonlight, mud-brick Mecca "
    "houses dark around the plaza, a few torch flames flickering. "
    "Camera: very slow aerial dolly forward. Cool blue moonlight with warm "
    "torch accents. Photorealistic, cinematic historical epic, volumetric light."
)
NEGATIVE = "modern objects, electric light, text, watermark"

# ---------------------------------------------------------------------------
# Test-specific overrides per model
# test_duration  — seconds to generate in the comparison (may differ from max_duration)
# force_refs     — if False, skip ref injection even if refs are loaded (norefs ablation)
# ---------------------------------------------------------------------------
_TEST_OVERRIDES: dict[str, dict] = {
    "seedance-v1.5-fast":  {"test_duration": 8,  "force_refs": True},
    "seedance-v2-ref":     {"test_duration": 8,  "force_refs": True},
    "seedance-v2-norefs":  {"test_duration": 8,  "force_refs": False},
    "kling-fast":          {"test_duration": 5,  "force_refs": True},
    "veo-3.1":             {"test_duration": 8,  "force_refs": True},
    "wan-v2.2":            {"test_duration": 8,  "force_refs": True},
    "ltx-video-13b":       {"test_duration": 8,  "force_refs": True},
}

MODELS = {
    key: {**VIDEO_MODELS[key], **_TEST_OVERRIDES.get(key, {"test_duration": 8, "force_refs": True})}
    for key in VIDEO_MODELS
}

OUT_DIR = Path("exports/model_test")


def upload_if_local(path_or_url: str | None) -> str | None:
    if not path_or_url:
        return None
    if str(path_or_url).startswith("http"):
        return path_or_url
    p = Path(path_or_url)
    if not p.exists():
        console.print(f"[yellow]Keyframe not found: {p} — running text-to-video instead.[/yellow]")
        return None
    console.print(f"[dim]Uploading keyframe {p} …[/dim]")
    return fal_client.upload_file(str(p))


def load_kaaba_refs() -> list[str]:
    """Load kaaba_plaza ref URLs from refs_index.json if available."""
    idx_path = Path("refs_index.json")
    if not idx_path.exists():
        return []
    idx = json.loads(idx_path.read_text())
    urls = [v["url"] for k, v in sorted(idx.items())
            if k.startswith("kaaba_plaza/") and v["kind"] == "image"]
    return urls[:8]


def run_model(key: str, spec: dict, keyframe_url: str | None,
              ref_urls: list[str], dry_run: bool) -> dict:
    duration     = spec["test_duration"]
    cost         = round(spec["cost_per_sec"] * duration, 3)
    effective_refs = ref_urls if spec.get("force_refs", spec["supports_refs"]) else []

    if dry_run:
        mode = "ref" if (spec["endpoint_ref"] and effective_refs) \
               else ("i2v" if keyframe_url else "t2v")
        return {"model": key, "success": True, "dry": True,
                "cost_usd": cost, "mode": mode, "duration": duration}

    args = {"prompt": SCENE_PROMPT, "duration": spec["duration_type"](duration)}
    if spec["supports_negative"]:
        args["negative_prompt"] = NEGATIVE
    if spec.get("extra_args"):
        args.update(spec["extra_args"])

    if spec["endpoint_ref"] and effective_refs:
        endpoint = spec["endpoint_ref"]
        image_urls = ([keyframe_url] + effective_refs)[:9] if keyframe_url else effective_refs[:9]
        args["image_urls"]      = image_urls
        args["resolution"]      = "720p"
        args["aspect_ratio"]    = "16:9"
        args["generate_audio"]  = False
        args["prompt"]         += " @Image1 defines the architectural style and lighting."
        mode = "ref"
    elif keyframe_url:
        endpoint = spec["endpoint_i2v"]
        args["image_url"] = keyframe_url
        mode = "i2v"
    else:
        endpoint = spec["endpoint_t2v"]
        mode = "t2v"

    console.print(f"  endpoint: [dim]{endpoint}[/dim]  mode: [cyan]{mode}[/cyan]")

    t0 = time.time()
    try:
        result    = fal_client.subscribe(endpoint, arguments=args)
        video_url = result["video"]["url"]
        elapsed   = round(time.time() - t0, 1)

        out_path = OUT_DIR / f"scene_008_{key}.mp4"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(httpx.get(video_url, timeout=300).content)

        return {"model": key, "success": True, "dry": False,
                "cost_usd": cost, "mode": mode, "duration": duration,
                "elapsed_s": elapsed, "path": str(out_path), "url": video_url}
    except Exception as e:
        return {"model": key, "success": False, "dry": False,
                "cost_usd": 0, "mode": mode, "error": str(e)[:120]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyframe", default=None,   help="Path or URL to keyframe image")
    ap.add_argument("--models",   default=None,   help="Comma-separated model keys (default: all)")
    ap.add_argument("--dry-run",  action="store_true")
    ap.add_argument("--play",     action="store_true", help="Auto-play results with ffplay when done")
    ap.add_argument("--no-refs",  action="store_true", help="Skip reference injection")
    args = ap.parse_args()

    fal_key = os.getenv("FAL_KEY")
    if not fal_key or fal_key.startswith("your_"):
        console.print("[red bold]FAL_KEY not set.[/red bold]  Open .env and set FAL_KEY.")
        sys.exit(1)
    os.environ["FAL_KEY"] = fal_key

    wanted    = [k.strip() for k in args.models.split(",")] if args.models else list(MODELS.keys())
    run_specs = {k: MODELS[k] for k in wanted if k in MODELS}
    if not run_specs:
        console.print(f"[red]Unknown models. Available: {list(MODELS.keys())}[/red]")
        sys.exit(1)

    keyframe_url = None if args.dry_run else upload_if_local(args.keyframe)
    ref_urls     = [] if args.no_refs else load_kaaba_refs()

    console.print(Panel(
        "[bold]Scene 008 — الكعبة ليلاً[/bold]\n[dim]Model comparison test[/dim]",
        expand=False,
    ))

    table = Table(title="Plan")
    table.add_column("Model key",  style="cyan")
    table.add_column("Label")
    table.add_column("Dur")
    table.add_column("Mode")
    table.add_column("Est. cost")
    table.add_column("Best for")
    total_cost = 0.0
    for key, spec in run_specs.items():
        eff  = ref_urls if spec.get("force_refs", spec["supports_refs"]) else []
        mode = "ref" if (spec["endpoint_ref"] and eff) else ("i2v" if args.keyframe else "t2v")
        cost = round(spec["cost_per_sec"] * spec["test_duration"], 3)
        total_cost += cost
        table.add_row(key, spec["label"][:35], f"{spec['test_duration']}s",
                      mode, f"${cost:.3f}", spec["note"][:30])
    console.print(table)
    console.print(f"\n[bold]Total estimated cost: ${total_cost:.2f}[/bold]")

    if ref_urls:
        console.print(f"[dim]Kaaba refs loaded: {len(ref_urls)} images[/dim]")
    else:
        console.print("[dim]No refs found — run: python refs/build_refs.py --prep --upload[/dim]")

    if args.dry_run:
        console.print("\n[green]Dry run complete.[/green]")
        return

    if input(f"\nRun {len(run_specs)} model(s) (~${total_cost:.2f})? [y/N]: ").lower() != "y":
        return

    results = []
    for i, (key, spec) in enumerate(run_specs.items(), 1):
        console.print(f"\n[{i}/{len(run_specs)}] [bold]{key}[/bold] …")
        res = run_model(key, spec, keyframe_url, ref_urls, dry_run=False)
        results.append(res)
        if res["success"]:
            console.print(f"  [green]OK[/green]  ${res['cost_usd']}  "
                          f"{res.get('elapsed_s', '?')}s  → {res.get('path', '')}")
        else:
            console.print(f"  [red]FAIL:[/red] {res.get('error', '?')}")

    console.print()
    summary = Table(title="Results — Scene 008")
    summary.add_column("Model",  style="cyan")
    summary.add_column("Status")
    summary.add_column("Mode")
    summary.add_column("Time")
    summary.add_column("Cost")
    summary.add_column("File")
    for r in results:
        status = "[green]OK[/green]" if r["success"] else "[red]FAIL[/red]"
        summary.add_row(
            r["model"], status, r.get("mode", "?"),
            f"{r.get('elapsed_s', '?')}s",
            f"${r.get('cost_usd', 0):.3f}",
            Path(r["path"]).name if r.get("path") else r.get("error", "")[:40],
        )
    console.print(summary)

    spent = sum(r.get("cost_usd", 0) for r in results if r["success"])
    console.print(f"\nTotal spent: [bold]${spent:.3f}[/bold]")
    console.print(f"Output dir:  [dim]{OUT_DIR.resolve()}[/dim]")

    if args.play:
        console.print("\n[yellow]Playing results (press Q to skip each)…[/yellow]")
        for r in results:
            if r.get("path") and Path(r["path"]).exists():
                subprocess.run(["ffplay", "-autoexit", "-window_title", r["model"], r["path"]],
                               check=False)
    else:
        paths = [r["path"] for r in results if r.get("path")]
        if paths:
            console.print("\nTo review:\n" + "\n".join(f"  ffplay {p}" for p in paths))


if __name__ == "__main__":
    main()
