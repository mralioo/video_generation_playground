"""
Batch generation pipeline.
Reads prompts.csv → generates all clips → saves to raw_clips/ → logs results.

prompts.csv columns:
  id, image_path, prompt, model, duration, priority
  priority "hero"  → raw_clips/hero/
  anything else    → raw_clips/broll/

Usage:
  python batch_pipeline.py --prompts prompts/prompts.csv --dry-run
  python batch_pipeline.py --prompts prompts/prompts.csv --pilot
  python batch_pipeline.py --prompts prompts/prompts.csv
"""

import csv
import json
import sys
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich.table import Table

sys.path.insert(0, str(Path(__file__).parent))
from generator import generate
from config import estimate_cost, PILOT_BATCH_SIZE

console = Console()


def load_prompts(csv_path: str) -> list[dict]:
    with open(csv_path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_batch(
    prompts: list[dict],
    output_dir: str = "raw_clips",
    dry_run: bool = False,
    pilot_only: bool = False,
) -> list[dict]:
    if pilot_only:
        prompts = prompts[:PILOT_BATCH_SIZE]
        console.print(f"[yellow]Pilot mode: running {len(prompts)} clips[/yellow]")

    total_cost = sum(
        estimate_cost(p.get("model", "fal/seedance-v1.5-fast"), 1, int(p.get("duration", 6)))
        for p in prompts
    )
    console.print(f"\n[bold]Estimated cost: ${total_cost:.2f} for {len(prompts)} clips[/bold]")

    if dry_run:
        console.print("[green]Dry run complete — no API calls made.[/green]")
        return []

    confirm = input(f"\nProceed with {len(prompts)} clips (~${total_cost:.2f})? [y/N]: ")
    if confirm.lower() != "y":
        console.print("Aborted.")
        return []

    results = []
    log_path = Path("logs") / f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
    log_path.parent.mkdir(exist_ok=True)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Generating clips...", total=len(prompts))

        for p in prompts:
            clip_id   = p["id"].zfill(4)
            priority  = p.get("priority", "normal")
            subfolder = "hero" if priority == "hero" else "broll"
            out_path  = f"{output_dir}/{subfolder}/{clip_id}.mp4"

            progress.update(task, description=f"[{clip_id}] {p['prompt'][:50]}...")

            result = generate(
                image_path=p.get("image_path") or None,
                prompt=p["prompt"],
                model=p.get("model", "seedance-v1.5-fast"),
                duration=int(p.get("duration", 6)),
                output_path=out_path,
            )
            result["id"] = clip_id
            results.append(result)

            with open(log_path, "a") as lf:
                lf.write(json.dumps(result) + "\n")

            status = "[green]OK[/green]" if result["success"] else f"[red]FAIL: {result.get('error','?')}[/red]"
            progress.console.print(f"  {clip_id}: {status}")
            progress.advance(task)

    success = [r for r in results if r["success"]]
    failed  = [r for r in results if not r["success"]]
    total_spent = sum(r.get("cost_usd", 0) for r in success)

    table = Table(title="Batch Summary")
    table.add_column("Metric");  table.add_column("Value", style="bold")
    table.add_row("Total clips",  str(len(results)))
    table.add_row("Successful",   f"[green]{len(success)}[/green]")
    table.add_row("Failed",       f"[red]{len(failed)}[/red]" if failed else "0")
    table.add_row("Total spent",  f"${total_spent:.2f}")
    table.add_row("Log file",     str(log_path))
    console.print(table)

    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompts",    default="prompts/prompts.csv")
    parser.add_argument("--output-dir", default="raw_clips")
    parser.add_argument("--dry-run",    action="store_true")
    parser.add_argument("--pilot",      action="store_true", help="Run only first 10 clips")
    args = parser.parse_args()

    prompts = load_prompts(args.prompts)
    run_batch(prompts, args.output_dir, dry_run=args.dry_run, pilot_only=args.pilot)
