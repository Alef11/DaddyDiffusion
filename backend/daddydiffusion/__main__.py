"""Entry point: ``python -m daddydiffusion [--dev] [--port N] [--no-browser]``."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import socket
import sys
import threading
import time
import webbrowser

import httpx
import uvicorn

from . import __version__
from .config import HOME


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _pick_port(preferred: int) -> int:
    for p in range(preferred, preferred + 20):
        if _port_free(p):
            return p
    raise SystemExit(f"No free port found near {preferred}")


def _open_browser_when_ready(url: str) -> None:
    def run() -> None:
        for _ in range(120):
            try:
                if httpx.get(f"{url}/api/health", timeout=1.0).status_code == 200:
                    webbrowser.open(url)
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)

    threading.Thread(target=run, daemon=True).start()


def main() -> None:
    ap = argparse.ArgumentParser(prog="daddydiffusion")
    ap.add_argument("--dev", action="store_true", help="development mode (UI served by Vite)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-engine", action="store_true", help="don't start ComfyUI (UI/API work only)")
    args = ap.parse_args()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    from .app import Services, create_app  # after logging setup below

    HOME.mkdir(parents=True, exist_ok=True)
    svc = Services()
    log_file = svc.paths.logs / "app.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file, encoding="utf-8")],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    port = _pick_port(args.port or (7860 if args.dev else svc.settings.value.port))
    url = f"http://127.0.0.1:{port}"
    (HOME / "runtime.json").write_text(json.dumps({"port": port, "pid": os.getpid(), "url": url, "version": __version__}))

    logging.getLogger("app").info("DaddyDiffusion %s - data in %s", __version__, svc.paths.data)
    logging.getLogger("app").info("Web UI: %s", url)
    if not args.dev and not args.no_browser and svc.settings.value.open_browser:
        _open_browser_when_ready(url)

    app = create_app(svc, start_engine=not args.no_engine)
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", ws_max_size=16 * 1024 * 1024)
    finally:
        (HOME / "runtime.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
