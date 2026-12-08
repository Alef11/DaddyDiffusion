"""Image library: SQLite index + PNG files with embedded parameters + thumbnails."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, PngImagePlugin

from .config import Paths

THUMB_SIZE = 384

_SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    model_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    addon_id TEXT,
    prompt TEXT NOT NULL,
    negative_prompt TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    steps INTEGER NOT NULL,
    cfg REAL NOT NULL,
    sampler TEXT NOT NULL,
    scheduler TEXT NOT NULL,
    seed INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL,
    path TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    favorite INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_images_created ON images(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_images_model ON images(model_id);
"""

_PUBLIC = (
    "id", "created_at", "model_id", "variant_id", "addon_id", "prompt", "negative_prompt", "width", "height",
    "steps", "cfg", "sampler", "scheduler", "seed", "duration_ms", "favorite",
)


class Gallery:
    def __init__(self, paths: Paths):
        self.paths = paths
        self._lock = threading.Lock()
        self._db = sqlite3.connect(paths.db, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.execute("PRAGMA journal_mode=WAL")

    # ---------- write ----------
    def add(self, src: Path, params: dict[str, Any], duration_ms: int) -> dict:
        """Move a freshly rendered image into the library and index it."""
        now = datetime.now()
        image_id = uuid.uuid4().hex[:16]
        day_dir = self.paths.outputs / now.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        dest = day_dir / f"{now.strftime('%H%M%S')}_{params['seed']}_{image_id[:6]}.png"

        meta = {k: params[k] for k in (
            "model_id", "variant_id", "addon_id", "prompt", "negative_prompt", "width", "height",
            "steps", "cfg", "sampler", "scheduler", "seed")}
        with Image.open(src) as im:
            info = PngImagePlugin.PngInfo()
            info.add_text("parameters", json.dumps(meta, ensure_ascii=False))
            info.add_text("Software", "DaddyDiffusion")
            im.save(dest, "PNG", pnginfo=info, compress_level=4)
            thumb = self.paths.thumbs / f"{image_id}.webp"
            t = im.convert("RGB")
            t.thumbnail((THUMB_SIZE, THUMB_SIZE * 2), Image.Resampling.LANCZOS)
            t.save(thumb, "WEBP", quality=82)
        src.unlink(missing_ok=True)

        row = {
            **meta,
            "id": image_id,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration_ms": duration_ms,
            "path": str(dest),
            "thumb_path": str(thumb),
            "favorite": 0,
        }
        cols = ", ".join(row)
        with self._lock:
            self._db.execute(f"INSERT INTO images ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            self._db.commit()
        return _public(row)

    def set_favorite(self, image_id: str, favorite: bool) -> dict | None:
        with self._lock:
            self._db.execute("UPDATE images SET favorite=? WHERE id=?", (int(favorite), image_id))
            self._db.commit()
        return self.get(image_id)

    def delete(self, image_id: str) -> bool:
        row = self._row(image_id)
        if row is None:
            return False
        for p in (row["path"], row["thumb_path"]):
            Path(p).unlink(missing_ok=True)
        with self._lock:
            self._db.execute("DELETE FROM images WHERE id=?", (image_id,))
            self._db.commit()
        return True

    # ---------- read ----------
    def _row(self, image_id: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()

    def get(self, image_id: str) -> dict | None:
        row = self._row(image_id)
        return _public(dict(row)) if row else None

    def file_paths(self, image_id: str) -> tuple[Path, Path] | None:
        row = self._row(image_id)
        return (Path(row["path"]), Path(row["thumb_path"])) if row else None

    def list(self, *, cursor: str | None, limit: int, q: str | None, model_id: str | None, favorite: bool | None) -> dict:
        where, args = [], []
        if cursor:
            where.append("created_at || id < ?")
            args.append(cursor)
        if q:
            where.append("(prompt LIKE ? OR CAST(seed AS TEXT) = ?)")
            args += [f"%{q}%", q]
        if model_id:
            where.append("model_id = ?")
            args.append(model_id)
        if favorite:
            where.append("favorite = 1")
        sql = "SELECT * FROM images"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at || id DESC LIMIT ?"
        args.append(limit + 1)
        with self._lock:
            rows = [dict(r) for r in self._db.execute(sql, args).fetchall()]
        more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (rows[-1]["created_at"] + rows[-1]["id"]) if more and rows else None
        return {"items": [_public(r) for r in rows], "next_cursor": next_cursor}

    def stats(self) -> dict:
        with self._lock:
            n = self._db.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        size = sum(f.stat().st_size for f in self.paths.outputs.rglob("*.png")) if n else 0
        return {"count": n, "bytes": size, "free": shutil.disk_usage(self.paths.outputs).free}


def _public(row: dict) -> dict:
    d = {k: row.get(k) for k in _PUBLIC}
    d["favorite"] = bool(d["favorite"])
    return d
