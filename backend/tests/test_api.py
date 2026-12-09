from pathlib import Path

from fastapi.testclient import TestClient

from daddydiffusion.app import Services, create_app
from daddydiffusion.config import SettingsStore

LOCAL = {"host": "127.0.0.1:7860"}


def make_client(tmp_path: Path) -> TestClient:
    store = SettingsStore(tmp_path / "settings.json")
    store.update({"data_dir": str(tmp_path / "data")})
    return TestClient(create_app(Services(store), start_engine=False), headers=LOCAL)


def test_models_and_bodies(tmp_path):
    with make_client(tmp_path) as c:
        models = c.get("/api/models").json()
        assert {m["id"] for m in models["models"]} == {"z-image-turbo", "qwen-image-2.1", "qwen-image-2.1-uncensored-omni"}
        # JSON bodies must be parsed as bodies (regression: they were treated as query params)
        r = c.post("/api/models/nope/download", json={"target": "variant:x"})
        assert r.status_code == 404
        r = c.put("/api/settings", json={"fast_mode": False, "hf_token": "secret"})
        assert r.status_code == 200 and r.json()["fast_mode"] is False and r.json()["hf_token"] == "********"
        r = c.post("/api/generate", json={"model_id": "z-image-turbo", "variant_id": "int8", "prompt": "x", "width": 1024,
                                           "height": 1024, "steps": 8, "cfg": 1, "sampler": "euler", "scheduler": "simple"})
        assert r.status_code == 400 and "not downloaded" in r.json()["detail"]
        assert c.get("/api/images").json() == {"items": [], "next_cursor": None}


def test_rejects_foreign_origin_and_host(tmp_path):
    with make_client(tmp_path) as c:
        assert c.post("/api/system/free-vram", headers={"origin": "https://evil.example"}).status_code == 403
        assert c.get("/api/health", headers={"host": "evil.example"}).status_code == 403
        assert c.get("/api/health").status_code == 200
