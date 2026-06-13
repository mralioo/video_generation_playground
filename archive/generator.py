"""
Unified video generator — route a job to any platform via one call.
Usage:
  python generator.py --prompt "..." --model seedance-v1.5-fast
  python generator.py --image keyframes/001.png --prompt "..." --model kling-fast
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
    "seedance-v1.5-fast":  ("fal",       "seedance-v1.5-fast"),
    "seedance-v2-fast":    ("fal",       "seedance-v2-fast"),
    "veo-3.1":             ("fal",       "veo-3.1"),
    "ltx-video":           ("replicate", "ltx-video"),
    "wan-2.2":             ("replicate", "wan-2.2"),
    "cogvideox":           ("replicate", "cogvideox"),
    "kling-fast":          ("kling",     "fast"),
    "kling-pro":           ("kling",     "pro"),
    "hailuo":              ("hailuo",    "video-01"),
}


def generate(
    image_path: str | None,
    prompt: str,
    model: str,
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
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
    parser = argparse.ArgumentParser(description="Generate a single video clip")
    parser.add_argument("--image",    type=str, default=None,                 help="Path or URL to keyframe image")
    parser.add_argument("--prompt",   type=str, required=True,                help="Scene description (English)")
    parser.add_argument("--model",    type=str, default="seedance-v1.5-fast", help="Model key")
    parser.add_argument("--duration", type=int, default=6,                    help="Clip duration in seconds")
    parser.add_argument("--output",   type=str, default="exports/output.mp4", help="Output file path")
    args = parser.parse_args()

    result = generate(args.image, args.prompt, args.model, args.duration, args.output)
    print(result)
    if not result["success"]:
        sys.exit(1)
