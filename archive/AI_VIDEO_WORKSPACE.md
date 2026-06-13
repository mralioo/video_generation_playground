# AI Video Generation Workspace — Agent Setup Guide

> **For AI coding agents:** Follow each phase in order. Every script is self-contained and runnable.
> Platform coverage: **fal.ai**, **Replicate**, **Google Veo (Vertex AI)**, **Kling AI**, **Hailuo (MiniMax)**.
> Target output: 30-minute historical audiobook companion video, cinematic + text overlays, Linux environment.

---

## Prerequisites the agent must verify first

```bash
# Check Python version (3.10+ required)
python3 --version

# Check FFmpeg
ffmpeg -version | head -1

# Check pip
pip --version

# Check available disk space (need at least 20GB for raw clips)
df -h ~
```

---

## Phase 0 — Project structure

```bash
mkdir -p ~/audiobook-video/{
  keyframes,
  raw_clips/broll,
  raw_clips/hero,
  approved,
  audio,
  exports,
  text_cards,
  logs,
  prompts
}

# Create .env file (agent fills in keys)
cat > ~/audiobook-video/.env << 'EOF'
FAL_KEY=your_fal_api_key_here
REPLICATE_API_TOKEN=your_replicate_token_here
GOOGLE_APPLICATION_CREDENTIALS=/path/to/gcp-service-account.json
KLING_ACCESS_KEY=your_kling_ak_here
KLING_SECRET_KEY=your_kling_sk_here
MINIMAX_API_KEY=your_minimax_key_here
MINIMAX_GROUP_ID=your_minimax_group_id_here
EOF

echo "Project structure created at ~/audiobook-video"
```

---

## Phase 1 — Install dependencies

```bash
cd ~/audiobook-video

# Core Python deps
pip install \
  fal-client \
  replicate \
  google-cloud-aiplatform \
  google-generativeai \
  requests \
  python-dotenv \
  Pillow \
  moviepy \
  tqdm \
  pandas \
  rich \
  httpx \
  aiohttp \
  asyncio

# System deps (Debian/Ubuntu)
sudo apt-get install -y ffmpeg imagemagick jq curl

# Verify all installs
python3 -c "import fal_client, replicate, PIL, moviepy, tqdm, pandas, rich; print('All Python deps OK')"
ffmpeg -version | head -1
echo "Setup complete"
```

---

## Phase 2 — Configuration & platform clients

**File: `~/audiobook-video/config.py`**

```python
import os
from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

BASE_DIR = Path(__file__).parent
KEYFRAMES_DIR   = BASE_DIR / "keyframes"
RAW_CLIPS_DIR   = BASE_DIR / "raw_clips"
APPROVED_DIR    = BASE_DIR / "approved"
AUDIO_DIR       = BASE_DIR / "audio"
EXPORTS_DIR     = BASE_DIR / "exports"
LOGS_DIR        = BASE_DIR / "logs"
PROMPTS_DIR     = BASE_DIR / "prompts"

# API keys
FAL_KEY             = os.getenv("FAL_KEY")
REPLICATE_TOKEN     = os.getenv("REPLICATE_API_TOKEN")
KLING_ACCESS_KEY    = os.getenv("KLING_ACCESS_KEY")
KLING_SECRET_KEY    = os.getenv("KLING_SECRET_KEY")
MINIMAX_API_KEY     = os.getenv("MINIMAX_API_KEY")
MINIMAX_GROUP_ID    = os.getenv("MINIMAX_GROUP_ID")

# Generation defaults
DEFAULT_DURATION    = 6       # seconds per clip
DEFAULT_RESOLUTION  = "720p"
PILOT_BATCH_SIZE    = 10      # clips to test before full run
GENERATION_RETRIES  = 2       # retries per failed clip

# Cost tracking (USD per second, approximate)
COST_PER_SEC = {
    "fal/seedance-v1.5-fast":  0.022,
    "fal/seedance-v2-fast":    0.242,
    "fal/veo-3.1":             0.030,
    "replicate/ltx-video":     0.020,
    "replicate/wan-2.2":       0.070,
    "kling/1.6-fast":          0.070,
    "kling/1.6-pro":           0.140,
    "hailuo/video-01":         0.080,
}

def estimate_cost(model: str, clips: int, duration: int = DEFAULT_DURATION) -> float:
    rate = COST_PER_SEC.get(model, 0.05)
    return round(rate * duration * clips, 2)
```

---

## Phase 3 — Platform API clients

### 3a. fal.ai client

**File: `~/audiobook-video/clients/fal_client_wrapper.py`**

```python
"""
fal.ai client — covers Seedance v1.5 Fast, Seedance v2, Veo 3.1
Docs: https://fal.ai/docs
"""

import os
import fal_client
import httpx
from pathlib import Path
from config import FAL_KEY, COST_PER_SEC

os.environ["FAL_KEY"] = FAL_KEY

FAL_MODELS = {
    "seedance-v1.5-fast":  "bytedance/seedance-1.5/fast/image-to-video",
    "seedance-v2-fast":    "bytedance/seedance-2.0/fast/image-to-video",
    "veo-3.1":             "google/veo-3.1/image-to-video",
    "ltx-video":           "lightricks/ltx-video/image-to-video",
    "wan-2.2":             "alibaba/wan-2.2/image-to-video",
}


def generate_video_fal(
    image_path: str | None,
    prompt: str,
    model: str = "seedance-v1.5-fast",
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
    """
    Generate a video clip from an image + prompt via fal.ai.
    Returns dict with keys: success, url, local_path, cost_usd, model
    """
    model_id = FAL_MODELS.get(model)
    if not model_id:
        raise ValueError(f"Unknown model: {model}. Available: {list(FAL_MODELS.keys())}")

    # Upload image if local path provided
    image_url = image_path
    if image_path and not image_path.startswith("http"):
        image_url = fal_client.upload_file(image_path)

    args = {
        "prompt": prompt,
        "duration": duration,
    }
    if image_url:
        args["image_url"] = image_url

    try:
        result = fal_client.subscribe(model_id, arguments=args)
        video_url = result["video"]["url"]

        # Download to local path
        response = httpx.get(video_url, timeout=120)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(response.content)

        cost = round(COST_PER_SEC.get(f"fal/{model}", 0.05) * duration, 4)
        return {"success": True, "url": video_url, "local_path": output_path, "cost_usd": cost, "model": model}

    except Exception as e:
        return {"success": False, "error": str(e), "model": model}


# Quick test
if __name__ == "__main__":
    result = generate_video_fal(
        image_path=None,
        prompt="ancient Rome, senate chamber, golden torch light, cinematic, 4K, slow pan",
        model="seedance-v1.5-fast",
        duration=6,
        output_path="exports/test_fal.mp4",
    )
    print(result)
```

---

### 3b. Replicate client

**File: `~/audiobook-video/clients/replicate_client.py`**

```python
"""
Replicate client — covers LTX-Video, Wan 2.2, CogVideoX, HunyuanVideo
Docs: https://replicate.com/docs
"""

import os
import replicate
import httpx
from pathlib import Path
from config import REPLICATE_TOKEN, COST_PER_SEC

os.environ["REPLICATE_API_TOKEN"] = REPLICATE_TOKEN

REPLICATE_MODELS = {
    "ltx-video":      "lightricks/ltx-video",
    "wan-2.2":        "alibaba-damo/wan2.2-t2v-14b",
    "cogvideox":      "chenxwh/cogvideox-5b",
    "hunyuanvideo":   "tencent/hunyuanvideo",
}


def generate_video_replicate(
    image_path: str | None,
    prompt: str,
    model: str = "ltx-video",
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
    """
    Generate a video via Replicate.
    Returns dict with keys: success, url, local_path, cost_usd, model
    """
    model_id = REPLICATE_MODELS.get(model)
    if not model_id:
        raise ValueError(f"Unknown model: {model}. Available: {list(REPLICATE_MODELS.keys())}")

    input_args = {
        "prompt": prompt,
        "num_frames": duration * 8,  # ~8fps for most models
        "width": 1280,
        "height": 720,
    }

    if image_path:
        if image_path.startswith("http"):
            input_args["image"] = image_path
        else:
            with open(image_path, "rb") as f:
                input_args["image"] = f

    try:
        output = replicate.run(model_id, input=input_args)
        video_url = str(output) if isinstance(output, str) else output[0]

        response = httpx.get(video_url, timeout=120)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(response.content)

        cost = round(COST_PER_SEC.get(f"replicate/{model}", 0.05) * duration, 4)
        return {"success": True, "url": video_url, "local_path": output_path, "cost_usd": cost, "model": model}

    except Exception as e:
        return {"success": False, "error": str(e), "model": model}


if __name__ == "__main__":
    result = generate_video_replicate(
        image_path=None,
        prompt="medieval castle courtyard, sunrise, cinematic wide shot, realistic",
        model="ltx-video",
        duration=6,
        output_path="exports/test_replicate.mp4",
    )
    print(result)
```

---

### 3c. Kling AI client

**File: `~/audiobook-video/clients/kling_client.py`**

```python
"""
Kling AI client (Kuaishou) — best human/face realism
API docs: https://klingai.com/api-docs
Auth: JWT signed with AK + SK
"""

import time
import hmac
import hashlib
import base64
import httpx
from pathlib import Path
from config import KLING_ACCESS_KEY, KLING_SECRET_KEY, COST_PER_SEC

KLING_BASE_URL = "https://api.klingai.com"


def _sign_jwt(ak: str, sk: str) -> str:
    """Generate Kling JWT token (valid 30 min)."""
    import json, struct

    header  = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=")
    payload = base64.urlsafe_b64encode(json.dumps({
        "iss": ak,
        "exp": int(time.time()) + 1800,
        "nbf": int(time.time()) - 5,
    }).encode()).rstrip(b"=")

    signing_input = header + b"." + payload
    signature = base64.urlsafe_b64encode(
        hmac.new(sk.encode(), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=")

    return (signing_input + b"." + signature).decode()


def generate_video_kling(
    image_path: str | None,
    prompt: str,
    model: str = "kling-v1-6",        # "kling-v1-6" | "kling-v1-6-pro"
    mode: str = "fast",                # "fast" | "pro"
    duration: int = 5,
    output_path: str = "output.mp4",
) -> dict:
    """Generate video via Kling API. Returns result dict."""
    token = _sign_jwt(KLING_ACCESS_KEY, KLING_SECRET_KEY)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    body = {
        "model": model,
        "prompt": prompt,
        "duration": str(duration),
        "mode": mode,
    }

    if image_path:
        if image_path.startswith("http"):
            body["image"] = image_path
        else:
            with open(image_path, "rb") as f:
                body["image"] = "data:image/png;base64," + base64.b64encode(f.read()).decode()

    with httpx.Client(timeout=30) as client:
        # Submit task
        r = client.post(f"{KLING_BASE_URL}/v1/videos/image2video", json=body, headers=headers)
        r.raise_for_status()
        task_id = r.json()["data"]["task_id"]

        # Poll until done (max 5 min)
        for _ in range(60):
            time.sleep(5)
            token = _sign_jwt(KLING_ACCESS_KEY, KLING_SECRET_KEY)  # refresh
            headers["Authorization"] = f"Bearer {token}"
            poll = client.get(f"{KLING_BASE_URL}/v1/videos/image2video/{task_id}", headers=headers)
            poll.raise_for_status()
            data = poll.json()["data"]

            if data["task_status"] == "succeed":
                video_url = data["task_result"]["videos"][0]["url"]
                resp = httpx.get(video_url, timeout=120)
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                with open(output_path, "wb") as f:
                    f.write(resp.content)
                cost = round(COST_PER_SEC.get(f"kling/{mode}", 0.07) * duration, 4)
                return {"success": True, "url": video_url, "local_path": output_path, "cost_usd": cost, "model": f"kling-{mode}"}

            elif data["task_status"] == "failed":
                return {"success": False, "error": data.get("task_status_msg", "unknown"), "model": "kling"}

    return {"success": False, "error": "timeout after 5 min", "model": "kling"}


if __name__ == "__main__":
    result = generate_video_kling(
        image_path=None,
        prompt="Roman general addressing legions at sunrise, epic wide shot, cinematic",
        model="kling-v1-6",
        mode="fast",
        duration=5,
        output_path="exports/test_kling.mp4",
    )
    print(result)
```

---

### 3d. Hailuo (MiniMax) client

**File: `~/audiobook-video/clients/hailuo_client.py`**

```python
"""
Hailuo / MiniMax client — best physics simulation (water, fire, crowds)
API docs: https://www.minimax.io/platform/document/video-generation
"""

import time
import httpx
from pathlib import Path
from config import MINIMAX_API_KEY, MINIMAX_GROUP_ID, COST_PER_SEC

MINIMAX_BASE = "https://api.minimax.io/v1"


def generate_video_hailuo(
    image_path: str | None,
    prompt: str,
    model: str = "video-01",
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
    """Generate video via Hailuo/MiniMax. Returns result dict."""
    headers = {
        "Authorization": f"Bearer {MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }

    body = {
        "model": model,
        "prompt": prompt,
        "duration": duration,
    }

    if image_path:
        if image_path.startswith("http"):
            body["first_frame_image"] = image_path
        else:
            import base64
            with open(image_path, "rb") as f:
                body["first_frame_image"] = "data:image/png;base64," + base64.b64encode(f.read()).decode()

    with httpx.Client(timeout=30) as client:
        # Submit
        r = client.post(
            f"{MINIMAX_BASE}/video_generation",
            json=body,
            headers=headers,
            params={"GroupId": MINIMAX_GROUP_ID},
        )
        r.raise_for_status()
        task_id = r.json()["task_id"]

        # Poll
        for _ in range(60):
            time.sleep(5)
            poll = client.get(
                f"{MINIMAX_BASE}/query/video_generation",
                params={"task_id": task_id, "GroupId": MINIMAX_GROUP_ID},
                headers=headers,
            )
            poll.raise_for_status()
            data = poll.json()

            if data["status"] == "Success":
                video_url = data["file_id"]  # MiniMax returns file_id, then fetch URL
                # Fetch download URL
                fetch = client.get(
                    f"{MINIMAX_BASE}/files/retrieve",
                    params={"file_id": video_url, "GroupId": MINIMAX_GROUP_ID},
                    headers=headers,
                )
                download_url = fetch.json()["file"]["download_url"]
                resp = httpx.get(download_url, timeout=120)
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                with open(output_path, "wb") as f:
                    f.write(resp.content)
                cost = round(COST_PER_SEC.get("hailuo/video-01", 0.08) * duration, 4)
                return {"success": True, "url": download_url, "local_path": output_path, "cost_usd": cost, "model": "hailuo"}

            elif data["status"] == "Fail":
                return {"success": False, "error": data.get("message", "unknown"), "model": "hailuo"}

    return {"success": False, "error": "timeout", "model": "hailuo"}


if __name__ == "__main__":
    result = generate_video_hailuo(
        image_path=None,
        prompt="ancient Greek fleet at sea, waves crashing, cinematic, stormy sky",
        model="video-01",
        duration=6,
        output_path="exports/test_hailuo.mp4",
    )
    print(result)
```

---

## Phase 4 — Unified generator (all platforms, one interface)

**File: `~/audiobook-video/generator.py`**

```python
"""
Unified video generator — route a job to any platform via one call.
Usage:
  python generator.py --image keyframes/001.png --prompt "..." --model seedance-v1.5-fast
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clients.fal_client_wrapper import generate_video_fal
from clients.replicate_client    import generate_video_replicate
from clients.kling_client        import generate_video_kling
from clients.hailuo_client       import generate_video_hailuo

PLATFORM_MAP = {
    # fal.ai
    "seedance-v1.5-fast":  ("fal",       "seedance-v1.5-fast"),
    "seedance-v2-fast":    ("fal",       "seedance-v2-fast"),
    "veo-3.1":             ("fal",       "veo-3.1"),
    # Replicate
    "ltx-video":           ("replicate", "ltx-video"),
    "wan-2.2":             ("replicate", "wan-2.2"),
    "cogvideox":           ("replicate", "cogvideox"),
    # Kling
    "kling-fast":          ("kling",     "fast"),
    "kling-pro":           ("kling",     "pro"),
    # Hailuo
    "hailuo":              ("hailuo",    "video-01"),
}


def generate(
    image_path: str | None,
    prompt: str,
    model: str,
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
    """Route generation to the correct platform client."""
    if model not in PLATFORM_MAP:
        raise ValueError(f"Unknown model '{model}'. Available:\n  " + "\n  ".join(PLATFORM_MAP.keys()))

    platform, model_id = PLATFORM_MAP[model]

    if platform == "fal":
        return generate_video_fal(image_path, prompt, model_id, duration, output_path)
    elif platform == "replicate":
        return generate_video_replicate(image_path, prompt, model_id, duration, output_path)
    elif platform == "kling":
        return generate_video_kling(image_path, prompt, "kling-v1-6", model_id, duration, output_path)
    elif platform == "hailuo":
        return generate_video_hailuo(image_path, prompt, "video-01", duration, output_path)
    else:
        raise ValueError(f"Unknown platform: {platform}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a video clip")
    parser.add_argument("--image",    type=str, default=None,                  help="Path or URL to keyframe image")
    parser.add_argument("--prompt",   type=str, required=True,                 help="Scene description")
    parser.add_argument("--model",    type=str, default="seedance-v1.5-fast",  help="Model to use")
    parser.add_argument("--duration", type=int, default=6,                     help="Clip duration in seconds")
    parser.add_argument("--output",   type=str, default="exports/output.mp4",  help="Output file path")
    args = parser.parse_args()

    result = generate(args.image, args.prompt, args.model, args.duration, args.output)
    print(result)
    if not result["success"]:
        sys.exit(1)
```

---

## Phase 5 — Batch pipeline (full automation)

**File: `~/audiobook-video/batch_pipeline.py`**

```python
"""
Batch generation pipeline.
Reads prompts.csv → generates all clips → saves to raw_clips/ → logs results.

prompts.csv format:
  id,image_path,prompt,model,duration,priority
  001,keyframes/001.png,"Roman forum golden hour",seedance-v1.5-fast,6,normal
  002,keyframes/002.png,"Caesar addressing senate",kling-fast,5,hero
"""

import csv
import json
import time
import asyncio
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich.table import Table

from generator import generate
from config import estimate_cost, PILOT_BATCH_SIZE

console = Console()


def load_prompts(csv_path: str) -> list[dict]:
    with open(csv_path) as f:
        return list(csv.DictReader(f))


def run_batch(
    prompts: list[dict],
    output_dir: str = "raw_clips",
    dry_run: bool = False,
    pilot_only: bool = False,
) -> list[dict]:
    """
    Run generation for all prompts.
    dry_run=True  → estimate cost only, no API calls.
    pilot_only=True → run only first PILOT_BATCH_SIZE clips.
    """
    if pilot_only:
        prompts = prompts[:PILOT_BATCH_SIZE]
        console.print(f"[yellow]Pilot mode: running {len(prompts)} clips[/yellow]")

    # Cost estimate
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

            # Log every result immediately
            with open(log_path, "a") as lf:
                lf.write(json.dumps(result) + "\n")

            status = "[green]OK[/green]" if result["success"] else f"[red]FAIL: {result.get('error','?')}[/red]"
            progress.console.print(f"  {clip_id}: {status}")
            progress.advance(task)

    # Summary table
    success = [r for r in results if r["success"]]
    failed  = [r for r in results if not r["success"]]
    total_spent = sum(r.get("cost_usd", 0) for r in success)

    table = Table(title="Batch Summary")
    table.add_column("Metric");  table.add_column("Value", style="bold")
    table.add_row("Total clips",     str(len(results)))
    table.add_row("Successful",      f"[green]{len(success)}[/green]")
    table.add_row("Failed",          f"[red]{len(failed)}[/red]" if failed else "0")
    table.add_row("Total spent",     f"${total_spent:.2f}")
    table.add_row("Log file",        str(log_path))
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
```

---

## Phase 6 — FFmpeg assembly pipeline

**File: `~/audiobook-video/assemble.py`**

```python
"""
Assemble approved clips + narration + music into a final video.
Usage:
  python assemble.py --audio audio/narration.wav --music audio/bg_music.mp3 --output exports/final.mp4
"""

import subprocess
import argparse
from pathlib import Path


def build_concat_list(approved_dir: str = "approved") -> str:
    clips = sorted(Path(approved_dir).glob("**/*.mp4"))
    if not clips:
        raise FileNotFoundError(f"No .mp4 files found in {approved_dir}/")
    list_path = "exports/filelist.txt"
    Path("exports").mkdir(exist_ok=True)
    with open(list_path, "w") as f:
        for clip in clips:
            f.write(f"file '../{clip}'\n")
    print(f"Found {len(clips)} clips → {list_path}")
    return list_path


def rough_cut(approved_dir: str, narration_path: str, output: str = "exports/rough_cut.mp4"):
    """Concat all approved clips, mux with narration."""
    list_path = build_concat_list(approved_dir)
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", list_path,
        "-i", narration_path,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        output,
    ]
    subprocess.run(cmd, check=True)
    print(f"Rough cut saved: {output}")


def add_music_and_mix(
    video_path: str,
    music_path: str,
    narration_path: str,
    output: str = "exports/mixed.mp4",
    music_vol: float = 0.12,
):
    """
    Mix narration (full volume) + music (ducked).
    music_vol: 0.0–1.0 — how loud the music is relative to narration.
    """
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", narration_path,
        "-i", music_path,
        "-filter_complex",
        f"[1:a]volume=1.0[narr];"
        f"[2:a]volume={music_vol}[music];"
        f"[narr][music]amix=inputs=2:duration=first[aout]",
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "320k",
        "-shortest",
        output,
    ]
    subprocess.run(cmd, check=True)
    print(f"Mixed audio saved: {output}")


def burn_text_overlay(
    video_path: str,
    text: str,
    output: str,
    x: int = 100,
    y: int = 50,
    font_size: int = 36,
    duration_sec: int = 3,
    start_sec: int = 0,
):
    """Burn a text overlay onto a clip at a specific timecode."""
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vf", (
            f"drawtext=text='{text}'"
            f":fontsize={font_size}:fontcolor=white"
            f":x={x}:y={y}"
            f":enable='between(t,{start_sec},{start_sec + duration_sec})'"
            f":box=1:boxcolor=black@0.5:boxborderw=8"
        ),
        "-c:a", "copy",
        output,
    ]
    subprocess.run(cmd, check=True)


def final_export(input_path: str, output: str = "exports/final_1080p.mp4"):
    """Encode final deliverable — H.264, AAC 320k, web-optimized."""
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-crf", "18", "-preset", "slow",
        "-c:a", "aac", "-b:a", "320k",
        "-movflags", "+faststart",
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2",
        output,
    ]
    subprocess.run(cmd, check=True)
    size_mb = round(Path(output).stat().st_size / 1_000_000, 1)
    print(f"Final export: {output} ({size_mb} MB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved",   default="approved")
    parser.add_argument("--narration",  default="audio/narration.wav")
    parser.add_argument("--music",      default="audio/bg_music.mp3")
    parser.add_argument("--output",     default="exports/final_1080p.mp4")
    args = parser.parse_args()

    rough_cut(args.approved, args.narration)
    add_music_and_mix("exports/rough_cut.mp4", args.music, args.narration)
    final_export("exports/mixed.mp4", args.output)
    print("Done!")
```

---

## Phase 7 — Interactive playground (CLI)

**File: `~/audiobook-video/playground.py`**

```python
"""
Interactive playground — test any model with any prompt from the terminal.
No CSV needed. Great for exploring prompts before committing to a full batch.

Usage:
  python playground.py
"""

import os
import subprocess
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, Confirm
from config import COST_PER_SEC

from generator import generate, PLATFORM_MAP

console = Console()

BANNER = """
[bold purple]AI Video Playground[/bold purple]
[dim]Test any model with any prompt. Results saved to exports/playground/[/dim]
"""

def show_models():
    table = Table(title="Available Models")
    table.add_column("Key",      style="cyan")
    table.add_column("Platform", style="green")
    table.add_column("Cost/6sec")
    table.add_column("Best for")

    info = {
        "seedance-v1.5-fast": ("fal.ai",    "$0.13", "Budget B-roll"),
        "seedance-v2-fast":   ("fal.ai",    "$1.45", "Premium quality"),
        "veo-3.1":            ("fal.ai",    "$0.18", "Cinematic + audio"),
        "ltx-video":          ("Replicate", "$0.12", "Fast iteration"),
        "wan-2.2":            ("Replicate", "$0.42", "Open source quality"),
        "cogvideox":          ("Replicate", "$0.15", "Free on Colab too"),
        "kling-fast":         ("Kling AI",  "$0.35", "Human/face realism"),
        "kling-pro":          ("Kling AI",  "$0.70", "4K hero shots"),
        "hailuo":             ("Hailuo",    "$0.48", "Physics/crowds"),
    }
    for key, (platform, cost, best) in info.items():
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

        prompt = Prompt.ask("[bold]Scene prompt[/bold]",
            default="ancient Rome, senate chamber, golden torch light, cinematic, 4K, slow pan")

        image_path = Prompt.ask(
            "[bold]Keyframe image path or URL[/bold] (leave blank for text-to-video)",
            default="",
        ) or None

        duration = int(Prompt.ask("[bold]Duration (seconds)[/bold]", default="6"))

        cost = round(COST_PER_SEC.get(f"fal/{model}", COST_PER_SEC.get(f"replicate/{model}", 0.05)) * duration, 4)
        console.print(f"\n[dim]Estimated cost: ~${cost:.3f}[/dim]")

        if not Confirm.ask("Generate?", default=True):
            continue

        out_name = f"exports/playground/{model}_{duration}s_{len(list(Path('exports/playground').glob('*.mp4')))}.mp4"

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
```

---

## Phase 8 — Sample prompts CSV

**File: `~/audiobook-video/prompts/prompts.csv`**

```csv
id,image_path,prompt,model,duration,priority
001,,photorealistic wide shot ancient Rome forum at sunrise golden light slow camera pan cinematic 4K,seedance-v1.5-fast,6,normal
002,,Julius Caesar walking through Roman senate chamber surrounded by senators dramatic torchlight cinematic,kling-fast,5,hero
003,,ancient Greek warships at sea stormy sky crashing waves epic battle formation realistic,hailuo,6,normal
004,,medieval Islamic scholar in grand library Baghdad manuscripts scrolls warm candlelight cinematic,seedance-v1.5-fast,6,normal
005,,Silk Road merchant caravan at sunset desert dunes camel silhouettes vast landscape cinematic,ltx-video,6,normal
006,,Socrates teaching students in Athens courtyard dappled sunlight philosophical discussion realistic,seedance-v1.5-fast,6,normal
007,,ancient Egyptian temple interior hieroglyphs torch flames flickering priests ceremony 4K,wan-2.2,6,normal
008,,Roman Colosseum interior crowd roaring gladiator arena dust and light realistic epic,hailuo,6,hero
009,,ancient Chinese emperor throne room ceremony golden light silk banners officials bowing,seedance-v1.5-fast,6,normal
010,,Aristotle manuscript writing candlelight dark study books scrolls close up cinematic,kling-fast,5,hero
```

---

## Phase 9 — One-command full run

```bash
cd ~/audiobook-video

# Step 1: Dry run to check cost estimate
python batch_pipeline.py --prompts prompts/prompts.csv --dry-run

# Step 2: Pilot — first 10 clips only
python batch_pipeline.py --prompts prompts/prompts.csv --pilot

# Step 3: Full batch (after pilot looks good)
python batch_pipeline.py --prompts prompts/prompts.csv

# Step 4: Review clips interactively
for f in raw_clips/**/*.mp4; do
  ffplay -autoexit "$f"
  read -p "Keep? (y/n): " k
  [ "$k" = "y" ] && cp "$f" approved/
done

# Step 5: Assemble final video
python assemble.py \
  --approved approved/ \
  --narration audio/narration.wav \
  --music audio/bg_music.mp3 \
  --output exports/final_1080p.mp4

# Step 6: Open playground for experiments
python playground.py
```

---

## Project file tree (final state)

```
audiobook-video/
├── .env                          # API keys (never commit)
├── config.py                     # All settings + cost table
├── generator.py                  # Unified generate() function
├── batch_pipeline.py             # Full batch automation
├── assemble.py                   # FFmpeg assembly + audio mix
├── playground.py                 # Interactive CLI playground
├── clients/
│   ├── fal_client_wrapper.py     # fal.ai (Seedance, Veo, LTX)
│   ├── replicate_client.py       # Replicate (LTX, Wan, CogVideoX)
│   ├── kling_client.py           # Kling AI
│   └── hailuo_client.py          # Hailuo / MiniMax
├── prompts/
│   └── prompts.csv               # Shot list
├── keyframes/                    # Input still images (001.png...)
├── raw_clips/
│   ├── broll/                    # Generated B-roll clips
│   └── hero/                     # Hero shot clips
├── approved/                     # Reviewed keeper clips
├── audio/
│   ├── narration.wav             # Clean audiobook narration
│   └── bg_music.mp3              # Background music
├── exports/
│   ├── playground/               # Playground test outputs
│   ├── rough_cut.mp4
│   ├── mixed.mp4
│   └── final_1080p.mp4
└── logs/                         # Generation logs (JSONL)
```

---

## Cost reference (2026, approximate)

| Model key | Platform | $/sec | 6-sec clip | $120 buys |
|---|---|---|---|---|
| seedance-v1.5-fast | fal.ai | $0.022 | $0.13 | ~900 clips |
| ltx-video | Replicate | $0.020 | $0.12 | ~1000 clips |
| veo-3.1 | fal.ai | $0.030 | $0.18 | ~660 clips |
| wan-2.2 | Replicate | $0.070 | $0.42 | ~285 clips |
| kling-fast | Kling AI | $0.070 | $0.42 | ~285 clips |
| hailuo | Hailuo | $0.080 | $0.48 | ~250 clips |
| seedance-v2-fast | fal.ai | $0.242 | $1.45 | ~82 clips |
| kling-pro | Kling AI | $0.140 | $0.84 | ~142 clips |

> Prices change frequently — always verify on the provider's live pricing page before a full run.
