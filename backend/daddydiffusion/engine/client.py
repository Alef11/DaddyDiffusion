"""Talks to the headless ComfyUI: queue prompts, stream progress, interrupt."""

from __future__ import annotations

import asyncio
import json
import logging
import struct
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx
import websockets

from .process import ComfyProcess

log = logging.getLogger("engine.client")


class EngineError(Exception):
    pass


class Interrupted(Exception):
    pass


@dataclass
class RunCallbacks:
    on_progress: Callable[[int, int], None]
    on_preview: Callable[[bytes, str], None]
    on_node: Callable[[str | None], None]


@dataclass
class _Run:
    prompt_id: str
    sampler_node: str
    callbacks: RunCallbacks
    done: asyncio.Future = field(default_factory=lambda: asyncio.get_running_loop().create_future())
    outputs: list[dict] = field(default_factory=list)


class ComfyClient:
    def __init__(self, proc: ComfyProcess):
        self.proc = proc
        self.client_id = uuid.uuid4().hex
        self._run: _Run | None = None
        self._ws_task: asyncio.Task | None = None
        self._object_info: dict[str, Any] | None = None

    def start(self) -> None:
        self._ws_task = asyncio.get_running_loop().create_task(self._ws_loop())

    # ---------- REST ----------
    async def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.proc.base_url, timeout=30.0)

    async def object_info(self, refresh: bool = False) -> dict[str, Any]:
        if self._object_info is None or refresh:
            async with await self._http() as c:
                r = await c.get("/object_info")
                r.raise_for_status()
                self._object_info = r.json()
        return self._object_info

    async def sampler_options(self) -> tuple[list[str], list[str]]:
        info = await self.object_info()
        req = info["KSampler"]["input"]["required"]
        return list(req["sampler_name"][0]), list(req["scheduler"][0])

    async def system_stats(self) -> dict | None:
        try:
            async with await self._http() as c:
                r = await c.get("/system_stats", timeout=3.0)
                return r.json() if r.status_code == 200 else None
        except httpx.HTTPError:
            return None

    async def interrupt(self) -> None:
        async with await self._http() as c:
            await c.post("/interrupt")

    async def free(self) -> None:
        async with await self._http() as c:
            await c.post("/free", json={"unload_models": True, "free_memory": True})

    # ---------- execution ----------
    async def run(self, graph: dict, sampler_node: str, callbacks: RunCallbacks) -> list[dict]:
        """Queue a graph and wait for it. Returns the SaveImage outputs (filename/subfolder/type)."""
        if self._run is not None:
            raise EngineError("Engine is busy")
        prompt_id = str(uuid.uuid4())
        self._run = run = _Run(prompt_id, sampler_node, callbacks)
        try:
            async with await self._http() as c:
                r = await c.post("/prompt", json={"prompt": graph, "client_id": self.client_id, "prompt_id": prompt_id})
            if r.status_code != 200:
                raise EngineError(_format_prompt_error(r))
            return await run.done
        finally:
            self._run = None

    async def _ws_loop(self) -> None:
        while True:
            if not await self.proc.wait_ready(None):
                continue
            url = f"ws://127.0.0.1:{self.proc.port}/ws?clientId={self.client_id}"
            try:
                async with websockets.connect(url, max_size=64 * 1024 * 1024, ping_interval=20) as ws:
                    log.info("connected to engine websocket")
                    async for msg in ws:
                        try:
                            if isinstance(msg, bytes):
                                self._on_binary(msg)
                            else:
                                self._on_json(json.loads(msg))
                        except Exception:
                            log.exception("bad engine message")
            except (OSError, websockets.WebSocketException) as e:
                log.debug("engine websocket closed: %s", e)
            run = self._run
            if run and not run.done.done():
                run.done.set_exception(EngineError("Lost connection to the engine (it may have crashed - see System > Engine log)."))
            await asyncio.sleep(1.0)

    def _on_json(self, msg: dict) -> None:
        run = self._run
        t, data = msg.get("type"), msg.get("data") or {}
        if run is None or data.get("prompt_id") not in (None, run.prompt_id):
            return
        if t == "progress":
            if str(data.get("node")) == run.sampler_node:
                run.callbacks.on_progress(int(data["value"]), int(data["max"]))
        elif t == "executing":
            run.callbacks.on_node(data.get("node"))
        elif t == "executed":
            imgs = (data.get("output") or {}).get("images") or []
            run.outputs.extend(i for i in imgs if i.get("type") == "output")
        elif t == "execution_success":
            if not run.done.done():
                run.done.set_result(run.outputs)
        elif t == "execution_interrupted":
            if not run.done.done():
                run.done.set_exception(Interrupted())
        elif t == "execution_error":
            if not run.done.done():
                err = f"{data.get('node_type', 'node')}: {data.get('exception_message', 'unknown error')}".strip()
                if "out of memory" in err.lower() or "OutOfMemory" in str(data.get("exception_type")):
                    err += "\nTip: lower the resolution, use a smaller variant, or set VRAM mode to 'low' in Settings."
                run.done.set_exception(EngineError(err))

    def _on_binary(self, msg: bytes) -> None:
        run = self._run
        if run is None or len(msg) < 8:
            return
        event = struct.unpack(">I", msg[:4])[0]
        if event == 1:  # PREVIEW_IMAGE: [type:u32][image]
            fmt = "image/png" if struct.unpack(">I", msg[4:8])[0] == 2 else "image/jpeg"
            run.callbacks.on_preview(msg[8:], fmt)
        elif event == 4:  # PREVIEW_IMAGE_WITH_METADATA: [len:u32][json][image]
            n = struct.unpack(">I", msg[4:8])[0]
            meta = json.loads(msg[8 : 8 + n])
            if meta.get("prompt_id") in (None, run.prompt_id):
                run.callbacks.on_preview(msg[8 + n :], meta.get("image_type", "image/jpeg"))


def _format_prompt_error(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return f"Engine rejected the job (HTTP {r.status_code})"
    parts = [body.get("error", {}).get("message", "Engine rejected the job")]
    for node_id, ne in (body.get("node_errors") or {}).items():
        for e in ne.get("errors", []):
            parts.append(f"[{ne.get('class_type', node_id)}] {e.get('message')}: {e.get('details')}")
    return "\n".join(parts)
