"""Event hub: fan-out of JSON events to every connected HUD client, plus
an in-process subscriber list for plugins.

All backend → HUD traffic goes through ``Hub.emit``. It is safe to call from
any thread (the audio player thread uses it for live levels).
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("tars.bus")

Listener = Callable[[dict[str, Any]], Awaitable[None]]


class Hub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._listeners: list[Listener] = []
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    # ── HUD clients ──────────────────────────────────────────
    async def add(self, ws: WebSocket) -> None:
        self._clients.add(ws)

    def remove(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def send(self, ws: WebSocket, event: dict[str, Any]) -> None:
        try:
            await ws.send_text(json.dumps(event, default=str))
        except Exception:  # client went away mid-send
            self.remove(ws)

    async def broadcast(self, event: dict[str, Any]) -> None:
        if self._clients:
            payload = json.dumps(event, default=str)
            dead = []
            for ws in list(self._clients):
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.remove(ws)
        for listener in list(self._listeners):
            try:
                await listener(event)
            except Exception:
                log.exception("bus listener failed")

    def emit(self, type_: str, **data: Any) -> None:
        """Fire-and-forget broadcast. Thread-safe."""
        event = {"type": type_, **data}
        if self.loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.loop.create_task(self.broadcast(event))
        else:
            asyncio.run_coroutine_threadsafe(self.broadcast(event), self.loop)

    # ── in-process listeners (plugins) ───────────────────────
    def subscribe(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)
