"""Hailuo / MiniMax client — best physics simulation (water, fire, crowds)."""

import time
import base64
import sys
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import MINIMAX_API_KEY, MINIMAX_GROUP_ID, COST_PER_SEC

MINIMAX_BASE = "https://api.minimax.io/v1"


def generate_video_hailuo(
    image_path: str | None,
    prompt: str,
    model: str = "video-01",
    duration: int = 6,
    output_path: str = "output.mp4",
) -> dict:
    headers = {
        "Authorization": f"Bearer {MINIMAX_API_KEY}",
        "Content-Type": "application/json",
    }

    body = {"model": model, "prompt": prompt, "duration": duration}

    if image_path:
        if image_path.startswith("http"):
            body["first_frame_image"] = image_path
        else:
            with open(image_path, "rb") as f:
                body["first_frame_image"] = "data:image/png;base64," + base64.b64encode(f.read()).decode()

    with httpx.Client(timeout=30) as client:
        r = client.post(
            f"{MINIMAX_BASE}/video_generation",
            json=body,
            headers=headers,
            params={"GroupId": MINIMAX_GROUP_ID},
        )
        r.raise_for_status()
        task_id = r.json()["task_id"]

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
                file_id = data["file_id"]
                fetch = client.get(
                    f"{MINIMAX_BASE}/files/retrieve",
                    params={"file_id": file_id, "GroupId": MINIMAX_GROUP_ID},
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
