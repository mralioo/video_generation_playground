"""fal.ai client — Seedance v1.5 Fast, Seedance v2, Veo 3.1"""

import os
import sys
import fal_client
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import FAL_KEY, COST_PER_SEC

os.environ["FAL_KEY"] = FAL_KEY or ""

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
    model_id = FAL_MODELS.get(model)
    if not model_id:
        raise ValueError(f"Unknown model: {model}. Available: {list(FAL_MODELS.keys())}")

    image_url = image_path
    if image_path and not image_path.startswith("http"):
        image_url = fal_client.upload_file(image_path)

    args = {"prompt": prompt, "duration": duration}
    if image_url:
        args["image_url"] = image_url

    try:
        result = fal_client.subscribe(model_id, arguments=args)
        video_url = result["video"]["url"]

        response = httpx.get(video_url, timeout=120)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(response.content)

        cost = round(COST_PER_SEC.get(f"fal/{model}", 0.05) * duration, 4)
        return {"success": True, "url": video_url, "local_path": output_path, "cost_usd": cost, "model": model}

    except Exception as e:
        return {"success": False, "error": str(e), "model": model}


if __name__ == "__main__":
    result = generate_video_fal(
        image_path=None,
        prompt="ancient Rome, senate chamber, golden torch light, cinematic, 4K, slow pan",
        model="seedance-v1.5-fast",
        duration=6,
        output_path="exports/test_fal.mp4",
    )
    print(result)
