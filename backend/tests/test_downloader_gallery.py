import http.server
import os
import threading
from pathlib import Path

import pytest
from PIL import Image

from daddydiffusion import downloader
from daddydiffusion.catalog import ModelFile
from daddydiffusion.config import Paths
from daddydiffusion.gallery import Gallery

PAYLOAD = os.urandom(3 * 1024 * 1024 + 123)


class RangeHandler(http.server.BaseHTTPRequestHandler):
    fail_once: set = set()

    def log_message(self, *a):
        pass

    def do_GET(self):
        rng = self.headers.get("Range")
        start, end = (int(x) for x in rng.split("=")[1].split("-"))
        if start not in RangeHandler.fail_once and start > 0:
            RangeHandler.fail_once.add(start)
            self.send_response(500)
            self.end_headers()
            return
        body = PAYLOAD[start : end + 1]
        self.send_response(206)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(PAYLOAD)}")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_segmented_download_with_retries(tmp_path, server, monkeypatch):
    monkeypatch.setattr(downloader, "SEGMENT_SIZE", 1024 * 1024)
    monkeypatch.setattr(downloader.time, "sleep", lambda s: None)
    f = ModelFile("k", "repo/x", "rev", "file.bin", "vae", len(PAYLOAD))
    monkeypatch.setattr(ModelFile, "url", property(lambda self: f"{server}/file.bin"))
    progress = []
    dest = tmp_path / "models" / "file.bin"
    downloader.download_file(f, dest, tmp_path / "dl", connections=3, cancel=threading.Event(), on_progress=progress.append)
    assert dest.read_bytes() == PAYLOAD
    assert sum(progress) == len(PAYLOAD)
    assert not list((tmp_path / "dl").glob("*.part*"))


def test_gallery_roundtrip(tmp_path):
    paths = Paths(tmp_path)
    paths.ensure()
    g = Gallery(paths)
    src = tmp_path / "render.png"
    Image.new("RGB", (64, 96), "red").save(src)
    params = dict(model_id="m", variant_id="v", addon_id=None, prompt="a red square", negative_prompt="",
                  width=64, height=96, steps=4, cfg=1.0, sampler="euler", scheduler="simple", seed=7)
    img = g.add(src, params, 1234)
    assert not src.exists()
    png, thumb = g.file_paths(img["id"])
    assert png.exists() and thumb.exists()
    with Image.open(png) as im:
        assert '"seed": 7' in im.text["parameters"]
    assert g.list(cursor=None, limit=10, q="red", model_id=None, favorite=None)["items"][0]["id"] == img["id"]
    assert g.set_favorite(img["id"], True)["favorite"] is True
    assert g.list(cursor=None, limit=10, q=None, model_id=None, favorite=True)["items"]
    assert g.delete(img["id"]) and not png.exists()
