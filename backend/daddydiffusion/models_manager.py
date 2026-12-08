"""Installed-state, download tasks and deletion for catalog models."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from . import catalog
from .catalog import FILES, ModelDef, ModelFile
from .config import Paths, SettingsStore
from .downloader import DownloadCancelled, download_file, free_space
from .events import hub

log = logging.getLogger(__name__)

TaskState = Literal["queued", "downloading", "completed", "failed", "cancelled"]


@dataclass
class DownloadTask:
    id: str
    model_id: str
    target: str  # "variant:<id>" or "addon:<id>"
    files: list[ModelFile]
    state: TaskState = "queued"
    bytes_done: int = 0
    bytes_total: int = 0
    current_file: str = ""
    error: str = ""
    speed: float = 0.0
    started_at: float = field(default_factory=time.time)
    cancel: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _samples: list[tuple[float, int]] = field(default_factory=list)

    def add(self, delta: int) -> None:
        with self._lock:
            self.bytes_done += delta

    def snapshot(self) -> dict:
        now = time.time()
        self._samples.append((now, self.bytes_done))
        self._samples = [s for s in self._samples if now - s[0] <= 5.0]
        if len(self._samples) >= 2:
            dt = self._samples[-1][0] - self._samples[0][0]
            self.speed = max(0.0, (self._samples[-1][1] - self._samples[0][1]) / dt) if dt > 0 else 0.0
        remaining = max(0, self.bytes_total - self.bytes_done)
        return {
            "id": self.id,
            "model_id": self.model_id,
            "target": self.target,
            "state": self.state,
            "bytes_done": self.bytes_done,
            "bytes_total": self.bytes_total,
            "current_file": self.current_file,
            "speed": self.speed,
            "eta": (remaining / self.speed) if self.speed > 0 else None,
            "error": self.error,
        }


class ModelManager:
    def __init__(self, paths: Paths, settings: SettingsStore):
        self.paths = paths
        self.settings = settings
        self.tasks: dict[str, DownloadTask] = {}
        self._file_locks: dict[str, asyncio.Lock] = {}

    # ---------- state ----------
    def file_path(self, f: ModelFile) -> Path:
        return self.paths.models / f.subdir / f.filename

    def file_installed(self, key: str) -> bool:
        f = FILES[key]
        p = self.file_path(f)
        return p.exists() and p.stat().st_size == f.size

    def files_for(self, model: ModelDef, target: str) -> list[ModelFile]:
        kind, _, tid = target.partition(":")
        if kind == "variant":
            v = model.variant(tid)
            return [FILES[k] for k in catalog.variant_file_keys(model, v)]
        if kind == "addon":
            return [FILES[model.addon(tid).file]]
        raise KeyError(f"Bad download target {target!r}")

    def target_installed(self, model: ModelDef, target: str) -> bool:
        return all(self.file_installed(f.key) for f in self.files_for(model, target))

    def active_task(self, model_id: str, target: str) -> DownloadTask | None:
        for t in self.tasks.values():
            if t.model_id == model_id and t.target == target and t.state in ("queued", "downloading"):
                return t
        return None

    def describe(self) -> list[dict]:
        out = []
        for m in catalog.MODELS:
            variants = []
            for v in m.variants:
                files = self.files_for(m, f"variant:{v.id}")
                task = self.active_task(m.id, f"variant:{v.id}")
                variants.append(
                    {
                        "id": v.id,
                        "name": v.name,
                        "description": v.description,
                        "note": v.note,
                        "installed": all(self.file_installed(f.key) for f in files),
                        "size_total": sum(f.size for f in files),
                        "size_missing": sum(f.size for f in files if not self.file_installed(f.key)),
                        "files": [
                            {"key": f.key, "filename": f.filename, "repo": f.repo, "size": f.size, "installed": self.file_installed(f.key)}
                            for f in files
                        ],
                        "defaults": _defaults(v.defaults) if v.defaults else None,
                        "fixed_steps": v.manual_sigmas is not None,
                        "task": task.snapshot() if task else None,
                    }
                )
            addons = []
            for a in m.addons:
                f = FILES[a.file]
                task = self.active_task(m.id, f"addon:{a.id}")
                addons.append(
                    {
                        "id": a.id,
                        "name": a.name,
                        "description": a.description,
                        "installed": self.file_installed(a.file),
                        "size_total": f.size,
                        "defaults": _defaults(a.defaults),
                        "task": task.snapshot() if task else None,
                    }
                )
            out.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "family": m.family,
                    "description": m.description,
                    "license": m.license,
                    "homepage": m.homepage,
                    "tags": m.tags,
                    "defaults": _defaults(m.defaults),
                    "presets": [{"label": p.label, "width": p.width, "height": p.height} for p in m.presets],
                    "variants": variants,
                    "addons": addons,
                    "installed": any(v["installed"] for v in variants),
                }
            )
        return out

    # ---------- downloads ----------
    def start_download(self, model_id: str, target: str) -> DownloadTask:
        model = catalog.get_model(model_id)
        if existing := self.active_task(model_id, target):
            return existing
        files = self.files_for(model, target)
        missing = [f for f in files if not self.file_installed(f.key)]
        need = sum(f.size for f in missing)
        free = free_space(self.paths.models)
        if need > free - 1024**3:
            raise RuntimeError(f"Not enough disk space: need {need / 1024**3:.1f} GB, {free / 1024**3:.1f} GB free on the data drive.")
        task = DownloadTask(id=uuid.uuid4().hex[:12], model_id=model_id, target=target, files=files, bytes_total=sum(f.size for f in files))
        self.tasks[task.id] = task
        asyncio.get_running_loop().create_task(self._run(task))
        hub.publish("download.update", task.snapshot())
        return task

    def cancel(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if task and task.state in ("queued", "downloading"):
            task.cancel.set()

    async def _run(self, task: DownloadTask) -> None:
        task.state = "downloading"
        reporter = asyncio.create_task(self._report(task))
        try:
            for f in task.files:
                lock = self._file_locks.setdefault(f.key, asyncio.Lock())
                async with lock:  # shared files (text encoder / VAE) are fetched once
                    task.current_file = f.filename
                    if self.file_installed(f.key):
                        task.add(f.size)
                        continue
                    s = self.settings.value
                    await asyncio.to_thread(
                        download_file,
                        f,
                        self.file_path(f),
                        self.paths.downloads,
                        token=s.hf_token,
                        connections=s.download_connections,
                        cancel=task.cancel,
                        on_progress=task.add,
                    )
            task.state = "completed"
            task.bytes_done = task.bytes_total
        except DownloadCancelled:
            task.state = "cancelled"
        except Exception as e:  # surfaced to the UI
            log.exception("download %s failed", task.id)
            task.state = "failed"
            task.error = str(e)
        finally:
            reporter.cancel()
            task.current_file = ""
            hub.publish("download.update", task.snapshot())
            hub.publish("models.changed", None)

    async def _report(self, task: DownloadTask) -> None:
        while True:
            await asyncio.sleep(0.5)
            hub.publish("download.update", task.snapshot())

    # ---------- deletion ----------
    def delete(self, model_id: str, target: str) -> list[str]:
        """Delete files of a variant/addon that no *other* installed target still needs."""
        model = catalog.get_model(model_id)
        if self.active_task(model_id, target):
            raise RuntimeError("Cancel the running download first.")
        keep: set[str] = set()
        for m in catalog.MODELS:
            for v in m.variants:
                t = f"variant:{v.id}"
                if (m.id, t) != (model_id, target) and self.target_installed(m, t):
                    keep.update(catalog.variant_file_keys(m, v))
        removed = []
        for f in self.files_for(model, target):
            if f.key in keep:
                continue
            p = self.file_path(f)
            if p.exists():
                p.unlink()
                removed.append(f.filename)
            for extra in (self.paths.downloads / (f.filename + ".part"), self.paths.downloads / (f.filename + ".part.json")):
                extra.unlink(missing_ok=True)
        hub.publish("models.changed", None)
        return removed


def _defaults(d: catalog.GenDefaults) -> dict:
    return {
        "steps": d.steps,
        "cfg": d.cfg,
        "sampler": d.sampler,
        "scheduler": d.scheduler,
        "width": d.width,
        "height": d.height,
        "negative_prompt": d.negative_prompt,
    }
