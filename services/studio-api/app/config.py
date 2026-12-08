"""studio-api configuration (environment)."""
import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://studio:studio@localhost:5432/studio")

MEDIA_URL = os.environ.get("MEDIA_URL", "http://localhost:8101")
GENERATION_URL = os.environ.get("GENERATION_URL", "http://localhost:8102")
VOICE_URL = os.environ.get("VOICE_URL", "http://localhost:8103")
MOTION_URL = os.environ.get("MOTION_URL", "http://localhost:8104")
AGENTS_URL = os.environ.get("AGENTS_URL", "http://localhost:8105")

# How other services reach this one (worker progress callbacks, agent tools/events).
PUBLIC_URL = os.environ.get("STUDIO_INTERNAL_URL", "http://localhost:8000").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")

_here = Path(__file__).resolve()
_root = _here.parents[3] if len(_here.parents) > 3 else _here.parent   # repo root in dev; unused in Docker (env set)
CONTEXT_DIR = Path(os.environ.get("CONTEXT_DIR") or (_root / "context"))
INTAKE_DIR = Path(os.environ.get("INTAKE_DIR") or (_root / "intake"))
FRONTEND_DIR = Path(os.environ.get("FRONTEND_DIR") or (_root / "services" / "frontend"))
