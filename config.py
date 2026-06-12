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
PROMPTS_ARABIC  = BASE_DIR / "prompts_arabic"

FAL_KEY             = os.getenv("FAL_KEY")
REPLICATE_TOKEN     = os.getenv("REPLICATE_API_TOKEN")
GOOGLE_API_KEY      = os.getenv("GOOGLE_API_KEY")
KLING_ACCESS_KEY    = os.getenv("KLING_ACCESS_KEY")
KLING_SECRET_KEY    = os.getenv("KLING_SECRET_KEY")
MINIMAX_API_KEY     = os.getenv("MINIMAX_API_KEY")
MINIMAX_GROUP_ID    = os.getenv("MINIMAX_GROUP_ID")

DEFAULT_DURATION    = 6
DEFAULT_RESOLUTION  = "720p"
PILOT_BATCH_SIZE    = 10
GENERATION_RETRIES  = 2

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
