"""
Interactive playground — test any model with any prompt from the terminal.
Usage:
  python playground.py
"""

import subprocess
import sys
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, Confirm

sys.path.insert(0, str(Path(__file__).parent))
from config import COST_PER_SEC
from generator import generate, PLATFORM_MAP

console = Console()

BANNER = """
[bold purple]AI Video Playground[/bold purple]
[dim]Test any model with any prompt. Results saved to exports/playground/[/dim]
"""

MODEL_INFO = {
    "seedance-v1.5-fast": ("fal.ai",    "$0.13", "Budget B-roll, fast"),
    "seedance-v2-fast":   ("fal.ai",    "$1.45", "Premium quality"),
    "veo-3.1":            ("fal.ai",    "$0.18", "Cinematic + native audio"),
    "ltx-video":          ("Replicate", "$0.12", "Fast iteration"),
    "wan-2.2":            ("Replicate", "$0.42", "Open source quality"),
    "cogvideox":          ("Replicate", "$0.15", "Free on Colab too"),
    "kling-fast":         ("Kling AI",  "$0.35", "Human/face realism"),
    "kling-pro":          ("Kling AI",  "$0.70", "4K hero shots"),
    "hailuo":             ("Hailuo",    "$0.48", "Physics/crowds/water"),
}


def show_models():
    table = Table(title="Available Models")
    table.add_column("Key",      style="cyan")
    table.add_column("Platform", style="green")
    table.add_column("Cost/6sec")
    table.add_column("Best for")
    for key, (platform, cost, best) in MODEL_INFO.items():
        table.add_row(key, platform, cost, best)
    console.print(table)


def play():
    console.print(Panel(BANNER))
    Path("exports/playground").mkdir(parents=True, exist_ok=True)

    while True:
        console.rule()
        show_models()

        model = Prompt.ask(
            "\n[bold]Choose model[/bold]",
            default="seedance-v1.5-fast",
            choices=list(PLATFORM_MAP.keys()),
        )

        prompt = Prompt.ask(
            "[bold]Scene prompt[/bold]",
            default="ancient city at golden hour, cinematic slow pan, 4K",
        )

        image_path = Prompt.ask(
            "[bold]Keyframe image path or URL[/bold] (blank = text-to-video)",
            default="",
        ) or None

        duration = int(Prompt.ask("[bold]Duration (seconds)[/bold]", default="6"))

        platform, _ = PLATFORM_MAP[model]
        key = f"fal/{model}" if platform == "fal" else f"{platform}/{model}"
        cost = round(COST_PER_SEC.get(key, 0.05) * duration, 4)
        console.print(f"\n[dim]Estimated cost: ~${cost:.3f}[/dim]")

        if not Confirm.ask("Generate?", default=True):
            continue

        idx = len(list(Path("exports/playground").glob("*.mp4")))
        out_name = f"exports/playground/{model}_{duration}s_{idx:03d}.mp4"

        console.print(f"\n[yellow]Generating via {model}...[/yellow]")
        result = generate(image_path, prompt, model, duration, out_name)

        if result["success"]:
            console.print(f"[green]Done![/green] Saved: {result['local_path']} (cost: ${result['cost_usd']})")
            if Confirm.ask("Play it now?", default=True):
                subprocess.Popen(["ffplay", "-autoexit", result["local_path"]])
        else:
            console.print(f"[red]Failed:[/red] {result.get('error', 'unknown error')}")

        if not Confirm.ask("\nGenerate another?", default=True):
            break

    console.print("\n[bold green]Playground session ended.[/bold green]")


if __name__ == "__main__":
    play()
