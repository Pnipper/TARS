"""Connectivity monitor.

* ``online``   — can we open a TCP connection to the cloud LLM host?
* ``local_ok`` — is the local inference server answering?

While the brain is locked to LOCAL, cloud probing is suspended entirely so that
TARS makes zero outbound connections in that mode.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from .brain.providers import ChatProvider
from .bus import Hub

log = logging.getLogger("tars.net")


class NetMonitor:
    def __init__(self, hub: Hub, cloud: ChatProvider, local: ChatProvider,
                 local_locked: Callable[[], bool], interval: float = 5.0):
        self.hub = hub
        self.cloud = cloud
        self.local = local
        self.local_locked = local_locked
        self.interval = interval
        self.online = True
        self.local_ok = False
        self.probing = True
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def snapshot(self) -> dict:
        return {"online": self.online, "local_ok": self.local_ok, "probing": self.probing}

    def poke(self) -> None:
        """Re-check immediately (e.g. after a mode switch)."""
        self._wake.set()

    async def _tcp(self, host: str, port: int, timeout: float = 1.5) -> bool:
        try:
            _r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
            w.close()
            return True
        except (OSError, asyncio.TimeoutError):
            return False

    async def check(self) -> None:
        before = self.snapshot()
        self.local_ok = await self.local.ping()
        if self.local_locked():
            self.probing = False          # air-gap: no cloud probes in LOCAL mode
        else:
            self.probing = True
            self.online = await self._tcp(*self.cloud.host)
        if self.snapshot() != before:
            log.info("net %s", self.snapshot())
            self.hub.emit("net", **self.snapshot())

    async def _run(self) -> None:
        while True:
            try:
                await self.check()
            except Exception:
                log.exception("net check failed")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), self.interval)
            except asyncio.TimeoutError:
                pass

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
