"""Resumable, multi-connection downloader for Hugging Face files.

Each file is split into fixed-size segments which N worker threads fetch with
HTTP Range requests and write at their offset into a preallocated ``.part``
file. Finished segments are recorded in a small JSON sidecar, so a cancelled
or crashed download resumes where it left off. When all segments are done the
size is verified and the file is atomically moved into the models folder.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from .catalog import ModelFile

log = logging.getLogger(__name__)

SEGMENT_SIZE = 64 * 1024 * 1024
READ_CHUNK = 1024 * 1024
USER_AGENT = "DaddyDiffusion/2.0"


class DownloadCancelled(Exception):
    pass


class DownloadError(Exception):
    pass


@dataclass
class FileProgress:
    done: int = 0
    total: int = 0


def _headers(token: str, url: str) -> dict[str, str]:
    h = {"User-Agent": USER_AGENT}
    if token and url.startswith("https://huggingface.co/"):
        h["Authorization"] = f"Bearer {token}"
    return h


def _segments(total: int) -> list[tuple[int, int]]:
    return [(start, min(start + SEGMENT_SIZE, total) - 1) for start in range(0, total, SEGMENT_SIZE)]


def download_file(
    f: ModelFile,
    dest: Path,
    part_dir: Path,
    *,
    token: str = "",
    connections: int = 8,
    cancel: threading.Event,
    on_progress: Callable[[int], None],
) -> None:
    """Blocking download of ``f`` to ``dest``. ``on_progress`` receives byte deltas."""
    if dest.exists() and dest.stat().st_size == f.size:
        on_progress(f.size)
        return

    part_dir.mkdir(parents=True, exist_ok=True)
    part = part_dir / (dest.name + ".part")
    state_file = part_dir / (dest.name + ".part.json")
    total = f.size
    segs = _segments(total)

    done_set: set[int] = set()
    if part.exists() and state_file.exists():
        try:
            state = json.loads(state_file.read_text())
            if state.get("size") == total and state.get("url") == f.url:
                done_set = set(state.get("done", []))
        except ValueError:
            done_set = set()
    if not done_set or not part.exists() or part.stat().st_size != total:
        done_set = set()
        with open(part, "wb") as fh:
            fh.truncate(total)

    already = sum(segs[i][1] - segs[i][0] + 1 for i in done_set)
    if already:
        on_progress(already)

    state_lock = threading.Lock()

    def save_state() -> None:
        tmp = state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"url": f.url, "size": total, "done": sorted(done_set)}))
        tmp.replace(state_file)

    pending = [i for i in range(len(segs)) if i not in done_set]
    pending.reverse()  # pop() from the end -> download in file order
    errors: list[BaseException] = []

    def worker() -> None:
        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0, read=60.0)) as client, open(part, "r+b") as fh:
            while not cancel.is_set() and not errors:
                with state_lock:
                    if not pending:
                        return
                    idx = pending.pop()
                start, end = segs[idx]
                for attempt in range(5):
                    if cancel.is_set():
                        return
                    written = 0
                    try:
                        headers = _headers(token, f.url) | {"Range": f"bytes={start}-{end}"}
                        with client.stream("GET", f.url, headers=headers) as r:
                            if r.status_code == 401 or r.status_code == 403:
                                raise DownloadError(f"Access denied ({r.status_code}) for {f.repo}. Add a Hugging Face token in Settings.")
                            if r.status_code == 404:
                                raise DownloadError(f"File not found: {f.repo}/{f.path}")
                            if r.status_code == 200:
                                raise DownloadError("Server does not support resumable (range) downloads")
                            if r.status_code != 206:  # 429 / 5xx / CDN hiccups: retry with backoff
                                raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
                            fh.seek(start)
                            for chunk in r.iter_bytes(READ_CHUNK):
                                if cancel.is_set():
                                    on_progress(-written)
                                    return
                                fh.write(chunk)
                                written += len(chunk)
                                on_progress(len(chunk))
                        if written != end - start + 1:
                            raise httpx.ReadError(f"short segment: {written} of {end - start + 1} bytes")
                        with state_lock:
                            done_set.add(idx)
                            save_state()
                        break
                    except DownloadError as e:
                        on_progress(-written)
                        errors.append(e)
                        return
                    except (httpx.HTTPError, OSError) as e:
                        on_progress(-written)
                        log.warning("segment %s of %s failed (attempt %s): %s", idx, dest.name, attempt + 1, e)
                        time.sleep(min(2**attempt, 15))
                else:
                    errors.append(DownloadError(f"Giving up on {dest.name} after repeated network errors"))
                    return

    n = max(1, min(connections, len(pending)))
    if pending:
        with ThreadPoolExecutor(max_workers=n, thread_name_prefix=f"dl-{dest.name[:16]}") as ex:
            for _ in range(n):
                ex.submit(worker)

    if errors:
        raise errors[0]
    if cancel.is_set():
        raise DownloadCancelled()
    if len(done_set) != len(segs) or part.stat().st_size != total:
        raise DownloadError(f"Incomplete download of {dest.name}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(part, dest)
    state_file.unlink(missing_ok=True)


def free_space(path: Path) -> int:
    path.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(path).free
