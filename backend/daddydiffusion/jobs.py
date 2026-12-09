"""Generation queue: one GPU worker, FIFO, batch support, cancel, live progress."""

from __future__ import annotations

import asyncio
import base64
import collections
import logging
import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from . import catalog
from .config import Paths, SettingsStore
from .engine.client import ComfyClient, EngineError, Interrupted, RunCallbacks
from .engine.process import ComfyProcess
from .engine.workflows import GenParams, build
from .events import hub
from .gallery import Gallery
from .models_manager import ModelManager

log = logging.getLogger(__name__)

MAX_SEED = 2**53 - 1  # JS-safe

JobState = Literal["queued", "running", "completed", "failed", "cancelled"]

_NODE_LABELS = {
    "UNETLoader": "Loading diffusion model",
    "LoraLoaderModelOnly": "Applying LoRA",
    "CLIPLoader": "Loading text encoder",
    "VAELoader": "Loading VAE",
    "CLIPTextEncode": "Encoding prompt",
    "TextEncodeQwenImage21": "Encoding prompt",
    "KSampler": "Sampling",
    "SamplerCustomAdvanced": "Sampling",
    "VAEDecode": "Decoding",
    "SaveImage": "Saving",
}


class GenerateRequest(BaseModel):
    model_id: str
    variant_id: str
    addon_id: str | None = None
    prompt: str = Field(min_length=1, max_length=8000)
    negative_prompt: str = Field(default="", max_length=4000)
    width: int = Field(ge=256, le=4096)
    height: int = Field(ge=256, le=4096)
    steps: int = Field(ge=1, le=150)
    cfg: float = Field(ge=0.0, le=30.0)
    sampler: str
    scheduler: str
    seed: int = Field(default=-1, ge=-1, le=MAX_SEED)
    batch_count: int = Field(default=1, ge=1, le=64)

    @field_validator("width", "height")
    @classmethod
    def _multiple_of_16(cls, v: int) -> int:
        return max(256, round(v / 16) * 16)


@dataclass
class Job:
    id: str
    request: GenerateRequest
    state: JobState = "queued"
    index: int = 0  # current image in batch
    step: int = 0
    total_steps: int = 0
    stage: str = ""
    error: str = ""
    images: list[dict] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    cancel_requested: bool = False

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "request": self.request.model_dump(),
            "state": self.state,
            "index": self.index,
            "step": self.step,
            "total_steps": self.total_steps,
            "stage": self.stage,
            "error": self.error,
            "images": self.images,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class JobQueue:
    def __init__(self, paths: Paths, settings: SettingsStore, proc: ComfyProcess, client: ComfyClient, models: ModelManager, gallery: Gallery):
        self.paths, self.settings, self.proc, self.client = paths, settings, proc, client
        self.models, self.gallery = models, gallery
        self._queue: asyncio.Queue[Job] = asyncio.Queue()
        self.jobs: collections.OrderedDict[str, Job] = collections.OrderedDict()
        self.current: Job | None = None
        self._last_preview = 0.0

    def start(self) -> None:
        asyncio.get_running_loop().create_task(self._worker())

    # ---------- API ----------
    def submit(self, req: GenerateRequest) -> Job:
        model = catalog.get_model(req.model_id)
        variant = model.variant(req.variant_id)
        if not self.models.target_installed(model, f"variant:{variant.id}"):
            raise ValueError(f"{model.name} ({variant.name}) is not downloaded yet.")
        if req.addon_id:
            model.addon(req.addon_id)
            if not self.models.target_installed(model, f"addon:{req.addon_id}"):
                raise ValueError("The selected LoRA add-on is not downloaded yet.")
        job = Job(id=uuid.uuid4().hex[:12], request=req)
        self.jobs[job.id] = job
        while len(self.jobs) > 100:
            oldest = next(iter(self.jobs.values()))
            if oldest.state in ("queued", "running"):
                break
            self.jobs.popitem(last=False)
        self._queue.put_nowait(job)
        self._emit(job)
        return job

    async def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.state not in ("queued", "running"):
            return False
        job.cancel_requested = True
        if job.state == "queued":
            job.state = "cancelled"
            job.finished_at = time.time()
            self._emit(job)
        else:
            await self.client.interrupt()
        return True

    def list(self) -> list[dict]:
        return [j.snapshot() for j in reversed(self.jobs.values())]

    # ---------- worker ----------
    def _emit(self, job: Job) -> None:
        hub.publish("job.update", job.snapshot())

    async def _worker(self) -> None:
        while True:
            job = await self._queue.get()
            if job.state != "queued":
                continue
            self.current = job
            try:
                await self._execute(job)
            except Interrupted:
                job.state = "cancelled"
            except (EngineError, ValueError, KeyError) as e:
                job.state, job.error = "failed", str(e)
            except Exception as e:
                log.exception("job %s crashed", job.id)
                job.state, job.error = "failed", f"Internal error: {e}"
            finally:
                job.finished_at = time.time()
                job.stage = ""
                self.current = None
                self._emit(job)
            if self._queue.empty() and self.settings.value.unload_when_idle:
                try:
                    await self.client.free()
                except Exception:
                    log.warning("could not free VRAM")

    async def _execute(self, job: Job) -> None:
        job.state, job.started_at, job.stage = "running", time.time(), "Waiting for engine"
        self._emit(job)
        if not await self.proc.wait_ready(600):
            raise EngineError("The engine did not start. See System > Engine log.")

        req = job.request
        model = catalog.get_model(req.model_id)
        variant = model.variant(req.variant_id)
        base_seed = req.seed if req.seed >= 0 else random.randint(0, 2**32 - 1)

        for i in range(req.batch_count):
            if job.cancel_requested:
                raise Interrupted()
            seed = (base_seed + i) % (MAX_SEED + 1) if req.seed >= 0 else (base_seed if i == 0 else random.randint(0, 2**32 - 1))
            params = GenParams(
                model_id=model.id, variant_id=variant.id, addon_id=req.addon_id,
                prompt=req.prompt, negative_prompt=req.negative_prompt,
                width=req.width, height=req.height, steps=req.steps, cfg=req.cfg,
                sampler=req.sampler, scheduler=req.scheduler, seed=seed,
                filename_prefix=f"dd/{job.id}_{i}",
            )
            built = build(model, variant, params)
            job.index, job.step = i, 0
            job.total_steps = len(variant.manual_sigmas.split(",")) - 1 if variant.manual_sigmas else req.steps
            job.stage = "Starting"
            self._emit(job)

            t0 = time.perf_counter()
            outputs = await self.client.run(built.graph, built.sampler_node, RunCallbacks(
                on_progress=lambda v, m, job=job: self._on_progress(job, v, m),
                on_preview=lambda data, fmt, job=job: self._on_preview(job, data, fmt),
                on_node=lambda node, job=job, g=built.graph: self._on_node(job, g, node),
            ))
            duration_ms = int((time.perf_counter() - t0) * 1000)
            if not outputs:
                raise EngineError("The engine finished without producing an image.")
            for o in outputs:
                src = self.paths.engine_out / o.get("subfolder", "") / o["filename"]
                meta = params.__dict__ | {"seed": seed}
                image = await asyncio.to_thread(self.gallery.add, Path(src), meta, duration_ms)
                job.images.append(image)
                hub.publish("gallery.added", image)
            self._emit(job)
        job.state = "completed"

    def _on_progress(self, job: Job, value: int, maximum: int) -> None:
        job.step, job.total_steps, job.stage = value, maximum, "Sampling"
        hub.publish("job.progress", {"id": job.id, "index": job.index, "step": value, "total_steps": maximum})

    def _on_preview(self, job: Job, data: bytes, fmt: str) -> None:
        now = time.monotonic()
        if now - self._last_preview < 0.15:
            return
        self._last_preview = now
        hub.publish("job.preview", {"id": job.id, "index": job.index, "image": f"data:{fmt};base64,{base64.b64encode(data).decode()}"})

    def _on_node(self, job: Job, graph: dict, node: str | None) -> None:
        if node is None:
            return
        label = _NODE_LABELS.get(graph.get(str(node), {}).get("class_type", ""))
        if label and label != job.stage:
            job.stage = label
            self._emit(job)
