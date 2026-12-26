import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "packages/studio_core"))
os.environ.setdefault("STUDIO_DATA_DIR", "/nonexistent")


def service(name: str, module: str):
    """The services all call their package `app`; a test gets the one it asks for."""
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[m]
    sys.path.insert(0, str(ROOT / "services" / name))
    try:
        return importlib.import_module(module)
    finally:
        sys.path.pop(0)


@pytest.fixture
def data(tmp_path, monkeypatch):
    from studio_core import storage
    monkeypatch.setattr(storage, "PROJECTS_DIR", tmp_path / "projects")
    return tmp_path
