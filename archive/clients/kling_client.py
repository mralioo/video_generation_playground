"""Kling AI client (Kuaishou) — best human/face realism. Auth: JWT signed with AK+SK."""

import time
import hmac
import hashlib
import base64
import json
import sys
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import KLING_ACCESS_KEY, KLING_SECRET_KEY, COST_PER_SEC

KLING_BASE_URL = "https://api.klingai.com"


def _sign_jwt(ak: str, sk: str) -> str:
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
    model: str = "kling-v1-6",
    mode: str = "fast",
    duration: int = 5,
    output_path: str = "output.mp4",
) -> dict:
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
        r = client.post(f"{KLING_BASE_URL}/v1/videos/image2video", json=body, headers=headers)
        r.raise_for_status()
        task_id = r.json()["data"]["task_id"]

        for _ in range(60):
            time.sleep(5)
            token = _sign_jwt(KLING_ACCESS_KEY, KLING_SECRET_KEY)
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
