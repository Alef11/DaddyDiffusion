"""Paths and persisted user settings.

Everything is resolved to absolute paths so the app works regardless of the
working directory it was started from (the launcher, a dev shell, a test).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parent.parent
COMFY_DIR = BACKEND_DIR / "vendor" / "ComfyUI"
# The launcher places the built UI next to the backend; in dev it's frontend/dist.
FRONTEND_DIST_CANDIDATES = [
    BACKEND_DIR / "web",
    BACKEND_DIR.parent / "frontend" / "dist",
]


def _default_home() -> Path:
    if env := os.environ.get("DD_HOME"):
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "DaddyDiffusion"


HOME = _default_home().resolve()
SETTINGS_FILE = HOME / "settings.json"

VramMode = Literal["auto", "high", "low"]


class Settings(BaseModel):
    data_dir: str = Field(default_factory=lambda: str(HOME / "data"))
    hf_token: str = ""
    # ComfyUI --fast: fp8 matmul / fp16 accumulation etc. Good speedup on RTX 40/50.
    fast_mode: bool = True
    vram_mode: VramMode = "auto"
    # Unload models from VRAM after the queue runs empty.
    unload_when_idle: bool = False
    port: int = 7860
    open_browser: bool = True
    download_connections: int = Field(default=8, ge=1, le=16)


class SettingsStore:
    def __init__(self, path: Path = SETTINGS_FILE):
        self._path = path
        self._lock = threading.Lock()
        self._settings = self._load()

    def _load(self) -> Settings:
        if self._path.exists():
            try:
                return Settings.model_validate_json(self._path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return Settings()

    @property
    def value(self) -> Settings:
        return self._settings

    def update(self, patch: dict) -> Settings:
        with self._lock:
            merged = self._settings.model_dump() | {k: v for k, v in patch.items() if v is not None}
            self._settings = Settings.model_validate(merged)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._settings.model_dump(), indent=2), encoding="utf-8")
            tmp.replace(self._path)
            return self._settings


class Paths:
    """All data locations, derived from the data dir chosen at startup."""

    def __init__(self, data_dir: str | Path):
        self.data = Path(data_dir).resolve()
        self.models = self.data / "models"
        self.outputs = self.data / "outputs"
        self.thumbs = self.data / "thumbs"
        self.engine = self.data / "engine"  # ComfyUI base dir (user/, temp/, input/)
        self.engine_out = self.engine / "output"
        self.downloads = self.data / "downloads"  # .part files
        self.db = self.data / "daddydiffusion.sqlite"
        self.logs = self.data / "logs"

    def ensure(self) -> None:
        for p in (self.models, self.outputs, self.thumbs, self.engine, self.engine_out, self.downloads, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        (self.engine / "custom_nodes").mkdir(exist_ok=True)
        for sub in ("diffusion_models", "text_encoders", "vae", "loras"):
            (self.models / sub).mkdir(exist_ok=True)


def frontend_dist() -> Path | None:
    for c in FRONTEND_DIST_CANDIDATES:
        if (c / "index.html").exists():
            return c
    return None
