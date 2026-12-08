"""Bundle everything the launcher needs into launcher/payload/payload.zip.

Usage: python scripts/make_payload.py <path-to-uv.exe>
"""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
COMFY = BACKEND / "vendor" / "ComfyUI"
DIST = ROOT / "frontend" / "dist"
OUT_DIR = ROOT / "launcher" / "payload"

SKIP_DIRS = {"__pycache__", ".git", ".github", ".pytest_cache", ".venv", "tests", "tests-unit", ".ruff_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def walk(base: Path):
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if any(part in SKIP_DIRS for part in rel.parts) or p.suffix in SKIP_SUFFIXES or not p.is_file():
            continue
        yield p, rel


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    uv_exe = Path(sys.argv[1])
    if not uv_exe.is_file():
        raise SystemExit(f"uv.exe not found: {uv_exe}")
    if not (COMFY / "main.py").exists():
        raise SystemExit("ComfyUI is not vendored - run scripts/fetch_comfy.ps1 first")
    if not (DIST / "index.html").exists():
        raise SystemExit("frontend/dist is missing - run `npm run build` in frontend/ first")

    entries: list[tuple[Path, str]] = []
    for p, rel in walk(BACKEND / "daddydiffusion"):
        entries.append((p, f"backend/daddydiffusion/{rel.as_posix()}"))
    for name in ("pyproject.toml", "uv.lock"):
        entries.append((BACKEND / name, f"backend/{name}"))
    for p, rel in walk(COMFY):
        entries.append((p, f"backend/vendor/ComfyUI/{rel.as_posix()}"))
    for p, rel in walk(DIST):
        entries.append((p, f"backend/web/{rel.as_posix()}"))
    entries.append((uv_exe, "uv.exe"))

    digest = hashlib.sha256()
    for p, arc in entries:
        digest.update(arc.encode())
        digest.update(p.read_bytes())
    version = (ROOT / "backend" / "daddydiffusion" / "__init__.py").read_text().split('"')[1]
    payload_id = f"{version}-{digest.hexdigest()[:10]}"

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "payload.zip"
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p, arc in entries:
            z.write(p, arc)
    (OUT_DIR / "payload.id").write_text(payload_id)
    print(f"payload {payload_id}: {len(entries)} files, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
