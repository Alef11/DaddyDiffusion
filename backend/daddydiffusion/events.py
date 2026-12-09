"""In-process pub/sub that fans events out to every connected UI websocket."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

log = logging.getLogger(__name__)


class EventHub:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def publish(self, type_: str, data: Any) -> None:
        """Publish from the event loop thread."""
        msg = {"type": type_, "data": data}
        for q in list(self._subscribers):
            if q.full():
                # Slow client: drop its oldest message rather than block everyone.
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(msg)

    def publish_threadsafe(self, type_: str, data: Any) -> None:
        """Publish from a worker thread."""
        if self._loop is None:
            return
        self._loop.call_soon_threadsafe(self.publish, type_, data)


hub = EventHub()
