"""Replicate client — LTX-Video, Wan 2.2, CogVideoX, HunyuanVideo"""

import os
import sys
import replicate
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import REPLICATE_TOKEN, COST_PER_SEC

os.environ["REPLICATE_API_TOKEN"] = REPLICATE_TOKEN or ""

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
    model_id = REPLICATE_MODELS.get(model)
    if not model_id:
        raise ValueError(f"Unknown model: {model}. Available: {list(REPLICATE_MODELS.keys())}")

    input_args = {
        "prompt": prompt,
        "num_frames": duration * 8,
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
