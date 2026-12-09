"""Runs the vendored ComfyUI as a headless child process."""

from __future__ import annotations

import asyncio
import collections
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from typing import Literal

import httpx

from .. import winjob
from ..config import COMFY_DIR, Paths, Settings
from ..events import hub

log = logging.getLogger("engine")

EngineState = Literal["stopped", "starting", "ready", "crashed"]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ComfyProcess:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.port = 0
        self.state: EngineState = "stopped"
        self.error = ""
        self.proc: subprocess.Popen | None = None
        self.log_lines: collections.deque[str] = collections.deque(maxlen=800)
        self._stopping = False
        self._restarts = 0
        self._settings: Settings | None = None
        self._ready = asyncio.Event()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def status(self) -> dict:
        return {"state": self.state, "error": self.error, "port": self.port, "restarts": self._restarts}

    def _set_state(self, state: EngineState, error: str = "") -> None:
        self.state = state
        self.error = error
        if state == "ready":
            self._ready.set()
        else:
            self._ready.clear()
        hub.publish("engine.status", self.status())

    async def wait_ready(self, timeout: float | None = None) -> bool:
        try:
            await asyncio.wait_for(self._ready.wait(), timeout)
            return True
        except TimeoutError:
            return False

    def _args(self, s: Settings) -> list[str]:
        p = self.paths
        args = [
            sys.executable, "-u", str(COMFY_DIR / "main.py"),
            "--listen", "127.0.0.1",
            "--port", str(self.port),
            "--disable-auto-launch",
            "--base-directory", str(p.engine),
            "--models-directory", str(p.models),
            "--output-directory", str(p.engine_out),
            "--preview-method", "auto",
            "--preview-size", "384",
            "--log-stdout",
        ]
        if s.fast_mode:
            args.append("--fast")
        if s.vram_mode == "high":
            args.append("--highvram")
        elif s.vram_mode == "low":
            args.append("--lowvram")
        return args

    async def start(self, settings: Settings) -> None:
        self._settings = settings
        self._stopping = False
        self.port = _free_port()
        self._set_state("starting")
        env = os.environ | {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        log.info("starting ComfyUI on port %s", self.port)
        self.proc = subprocess.Popen(
            self._args(settings),
            cwd=str(COMFY_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            creationflags=flags,
        )
        if sys.platform == "win32":
            winjob.assign(int(self.proc._handle))  # type: ignore[attr-defined]
        threading.Thread(target=self._pump_logs, args=(self.proc,), daemon=True, name="comfy-log").start()
        asyncio.get_running_loop().create_task(self._supervise(self.proc))

    def _pump_logs(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        logfile = open(self.paths.logs / "engine.log", "a", encoding="utf-8", errors="replace")
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip()
                self.log_lines.append(line)
                logfile.write(line + "\n")
                logfile.flush()
                hub.publish_threadsafe("engine.log", line)
        finally:
            logfile.close()

    async def _supervise(self, proc: subprocess.Popen) -> None:
        started = time.monotonic()
        async with httpx.AsyncClient(timeout=2.0) as client:
            while proc.poll() is None:
                if self.state == "starting":
                    try:
                        r = await client.get(f"{self.base_url}/system_stats")
                        if r.status_code == 200:
                            log.info("ComfyUI ready after %.1fs", time.monotonic() - started)
                            self._set_state("ready")
                    except httpx.HTTPError:
                        pass
                await asyncio.sleep(0.5)
        if self._stopping or proc is not self.proc:
            return
        tail = "\n".join(list(self.log_lines)[-25:])
        log.error("ComfyUI exited with code %s", proc.returncode)
        self._set_state("crashed", f"Engine exited with code {proc.returncode}.\n{tail}")
        if self._restarts < 3 and self._settings is not None:
            self._restarts += 1
            await asyncio.sleep(2)
            await self.start(self._settings)

    async def stop(self) -> None:
        self._stopping = True
        proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                await asyncio.to_thread(proc.wait, 10)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._set_state("stopped")

    async def restart(self, settings: Settings) -> None:
        await self.stop()
        self._restarts = 0
        await self.start(settings)
