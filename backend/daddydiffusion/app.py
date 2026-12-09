"""FastAPI application: REST API, live websocket and the built web UI."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware

from . import __version__, catalog
from .config import Paths, SettingsStore, frontend_dist
from .engine.client import ComfyClient
from .engine.process import ComfyProcess
from .events import hub
from .gallery import Gallery
from .jobs import GenerateRequest, JobQueue
from .models_manager import ModelManager
from .monitor import Monitor

log = logging.getLogger("app")

FALLBACK_SAMPLERS = ["euler", "euler_ancestral", "res_multistep", "er_sde", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_sde", "heun", "uni_pc", "deis", "lcm"]
FALLBACK_SCHEDULERS = ["simple", "normal", "beta", "karras", "exponential", "sgm_uniform", "ddim_uniform"]
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


class SettingsPatch(BaseModel):
    data_dir: str | None = None
    hf_token: str | None = None
    fast_mode: bool | None = None
    vram_mode: Literal["auto", "high", "low"] | None = None
    unload_when_idle: bool | None = None
    open_browser: bool | None = None
    download_connections: int | None = None


class DownloadBody(BaseModel):
    target: str  # "variant:<id>" | "addon:<id>"


class ImagePatch(BaseModel):
    favorite: bool


class OpenFolderBody(BaseModel):
    which: Literal["outputs", "models", "data", "logs"]


class Services:
    def __init__(self, settings: SettingsStore | None = None) -> None:
        self.settings = settings or SettingsStore()
        self.paths = Paths(self.settings.value.data_dir)
        self.paths.ensure()
        self.engine = ComfyProcess(self.paths)
        self.client = ComfyClient(self.engine)
        self.models = ModelManager(self.paths, self.settings)
        self.gallery = Gallery(self.paths)
        self.queue = JobQueue(self.paths, self.settings, self.engine, self.client, self.models, self.gallery)
        self.monitor = Monitor(self.paths)


def create_app(services: Services | None = None, start_engine: bool = True) -> FastAPI:
    svc = services or Services()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.bind_loop(asyncio.get_running_loop())
        if start_engine:
            await svc.engine.start(svc.settings.value)
        svc.client.start()
        svc.queue.start()
        monitor_task = asyncio.create_task(svc.monitor.run())
        yield
        monitor_task.cancel()
        await svc.engine.stop()

    app = FastAPI(title="DaddyDiffusion", version=__version__, lifespan=lifespan)
    app.state.svc = svc
    app.add_middleware(LocalOnlyMiddleware)

    # ---------------- health / settings ----------------
    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": __version__, "engine": svc.engine.status()}

    @app.get("/api/settings")
    async def get_settings():
        return _settings_out(svc)

    @app.put("/api/settings")
    async def put_settings(patch: SettingsPatch):
        before = svc.settings.value
        if patch.data_dir is not None:
            p = Path(patch.data_dir).expanduser()
            if not p.is_absolute():
                raise HTTPException(400, "Data folder must be an absolute path")
            try:
                p.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise HTTPException(400, f"Cannot use that folder: {e}") from e
        after = svc.settings.update(patch.model_dump(exclude_none=True))
        engine_changed = (before.fast_mode, before.vram_mode) != (after.fast_mode, after.vram_mode)
        if engine_changed and svc.queue.current is None:
            asyncio.create_task(svc.engine.restart(after))
        return _settings_out(svc) | {"engine_restarting": engine_changed and svc.queue.current is None}

    # ---------------- models / downloads ----------------
    @app.get("/api/models")
    async def list_models():
        samplers, schedulers = FALLBACK_SAMPLERS, FALLBACK_SCHEDULERS
        if svc.engine.state == "ready":
            try:
                samplers, schedulers = await svc.client.sampler_options()
            except Exception:
                pass
        return {"models": svc.models.describe(), "samplers": samplers, "schedulers": schedulers}

    @app.post("/api/models/{model_id}/download")
    async def download(model_id: str, body: DownloadBody):
        try:
            task = svc.models.start_download(model_id, body.target)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
        return task.snapshot()

    @app.get("/api/downloads")
    async def downloads():
        return [t.snapshot() for t in svc.models.tasks.values()]

    @app.post("/api/downloads/{task_id}/cancel")
    async def cancel_download(task_id: str):
        svc.models.cancel(task_id)
        return {"ok": True}

    @app.delete("/api/models/{model_id}")
    async def delete_model(model_id: str, target: str = Query(...)):
        cur = svc.queue.current
        if cur and cur.request.model_id == model_id:
            raise HTTPException(409, "This model is generating right now.")
        try:
            if svc.engine.state == "ready":
                await svc.client.free()  # release file handles before deleting
            removed = svc.models.delete(model_id, target)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except (RuntimeError, OSError) as e:
            raise HTTPException(409, str(e)) from e
        return {"removed": removed}

    # ---------------- generation ----------------
    @app.post("/api/generate")
    async def generate(req: GenerateRequest):
        try:
            job = svc.queue.submit(req)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return job.snapshot()

    @app.get("/api/queue")
    async def queue():
        return svc.queue.list()

    @app.post("/api/queue/{job_id}/cancel")
    async def cancel_job(job_id: str):
        return {"ok": await svc.queue.cancel(job_id)}

    # ---------------- gallery ----------------
    @app.get("/api/images")
    async def images(
        cursor: str | None = None,
        limit: int = Query(60, ge=1, le=200),
        q: str | None = None,
        model: str | None = None,
        favorite: bool | None = None,
    ):
        return svc.gallery.list(cursor=cursor, limit=limit, q=q, model_id=model, favorite=favorite)

    @app.get("/api/images/{image_id}")
    async def image(image_id: str):
        if (img := svc.gallery.get(image_id)) is None:
            raise HTTPException(404, "Image not found")
        return img

    @app.patch("/api/images/{image_id}")
    async def patch_image(image_id: str, body: ImagePatch):
        if (img := svc.gallery.set_favorite(image_id, body.favorite)) is None:
            raise HTTPException(404, "Image not found")
        return img

    @app.delete("/api/images/{image_id}")
    async def delete_image(image_id: str):
        if not svc.gallery.delete(image_id):
            raise HTTPException(404, "Image not found")
        hub.publish("gallery.deleted", {"id": image_id})
        return {"ok": True}

    @app.get("/api/images/{image_id}/file")
    async def image_file(image_id: str, download: bool = False):
        paths = svc.gallery.file_paths(image_id)
        if not paths or not paths[0].exists():
            raise HTTPException(404, "Image file missing")
        return FileResponse(
            paths[0], media_type="image/png",
            filename=paths[0].name if download else None,
            headers={"Cache-Control": "private, max-age=31536000, immutable"},
        )

    @app.get("/api/images/{image_id}/thumb")
    async def image_thumb(image_id: str):
        paths = svc.gallery.file_paths(image_id)
        if not paths or not paths[1].exists():
            raise HTTPException(404, "Thumbnail missing")
        return FileResponse(paths[1], media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    # ---------------- system ----------------
    @app.get("/api/system")
    async def system():
        stats = await svc.client.system_stats() if svc.engine.state == "ready" else None
        return {
            "static": svc.monitor.static,
            "history": list(svc.monitor.history),
            "engine": svc.engine.status(),
            "engine_info": (stats or {}).get("system"),
            "engine_log": list(svc.engine.log_lines)[-300:],
            "gallery": await asyncio.to_thread(svc.gallery.stats),
            "paths": {"data": str(svc.paths.data), "models": str(svc.paths.models), "outputs": str(svc.paths.outputs)},
            "version": __version__,
        }

    @app.post("/api/system/free-vram")
    async def free_vram():
        if svc.engine.state != "ready":
            raise HTTPException(409, "Engine is not running")
        await svc.client.free()
        return {"ok": True}

    @app.post("/api/system/restart-engine")
    async def restart_engine():
        if svc.queue.current is not None:
            raise HTTPException(409, "Wait for the current generation to finish.")
        asyncio.create_task(svc.engine.restart(svc.settings.value))
        return {"ok": True}

    @app.post("/api/system/open-folder")
    async def open_folder(body: OpenFolderBody):
        folder = getattr(svc.paths, body.which)
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        else:
            raise HTTPException(501, "Only supported on Windows")
        return {"ok": True}

    # ---------------- websocket ----------------
    @app.websocket("/api/ws")
    async def ws(socket: WebSocket):
        if not _origin_ok(socket.headers.get("origin"), socket.headers.get("host")):
            await socket.close(code=4403)
            return
        await socket.accept()
        q = hub.subscribe()
        try:
            await socket.send_json({"type": "hello", "data": {
                "version": __version__,
                "engine": svc.engine.status(),
                "jobs": svc.queue.list(),
                "downloads": [t.snapshot() for t in svc.models.tasks.values()],
                "system": svc.monitor.history[-1] if svc.monitor.history else None,
            }})
            while True:
                await socket.send_json(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            hub.unsubscribe(q)

    # ---------------- UI ----------------
    dist = frontend_dist()
    if dist:
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def _settings_out(svc: Services) -> dict:
    s = svc.settings.value.model_dump()
    s["hf_token"] = "********" if s["hf_token"] else ""
    s["hf_token_set"] = bool(svc.settings.value.hf_token)
    s["active_data_dir"] = str(svc.paths.data)
    s["restart_required"] = Path(s["data_dir"]).resolve() != svc.paths.data
    return s


def _host_only(host: str | None) -> str:
    if not host:
        return ""
    if host.startswith("["):
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0]


def _origin_ok(origin: str | None, host: str | None) -> bool:
    if _host_only(host) not in ALLOWED_HOSTS:
        return False
    if origin is None:
        return True
    return (urlparse(origin).hostname or "") in {"127.0.0.1", "localhost", "::1"}


class LocalOnlyMiddleware(BaseHTTPMiddleware):
    """Blocks DNS-rebinding and cross-site requests from other web pages."""

    async def dispatch(self, request: Request, call_next):
        if request.scope["type"] == "http":
            origin = request.headers.get("origin")
            if not _origin_ok(origin if request.method not in ("GET", "HEAD") else None, request.headers.get("host")):
                return JSONResponse({"detail": "Forbidden"}, status_code=403)
        return await call_next(request)
