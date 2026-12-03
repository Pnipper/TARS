"""Confirmation broker — the single gate for every high-impact action.

Any plugin or sub-agent calls ``await confirm.request(...)``. The HUD shows a
modal overlay; the coroutine resumes with True/False once the user decides
(or False on timeout). Phase 2 will also accept a spoken "confirm"/"cancel".
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Literal

from .bus import Hub

Severity = Literal["info", "warn", "danger"]


class ConfirmBroker:
    def __init__(self, hub: Hub):
        self.hub = hub
        self._pending: dict[str, tuple[asyncio.Future, dict]] = {}

    async def request(self, title: str, detail: str = "", severity: Severity = "warn",
                      source: str = "TARS", require_pin: bool = False, timeout: float = 120.0) -> bool:
        cid = uuid.uuid4().hex[:10]
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        card = {"id": cid, "title": title, "detail": detail, "severity": severity,
                "source": source, "require_pin": require_pin, "timeout": timeout}
        self._pending[cid] = (fut, card)
        self.hub.emit("confirm.request", **card)
        try:
            return bool(await asyncio.wait_for(fut, timeout))
        except asyncio.TimeoutError:
            return False
        finally:
            self._pending.pop(cid, None)
            self.hub.emit("confirm.resolved", id=cid)

    def respond(self, cid: str, approved: bool, pin: str | None = None) -> None:
        entry = self._pending.get(cid)
        if not entry:
            return
        fut, card = entry
        if card["require_pin"] and approved and not self._check_pin(pin):
            self.hub.emit("notice", level="warn", text="PIN rejected.")
            return
        if not fut.done():
            fut.set_result(approved)

    def pending(self) -> list[dict]:
        return [card for _f, card in self._pending.values()]

    @staticmethod
    def _check_pin(pin: str | None) -> bool:
        # Phase 4 (Home): verify against a salted hash in the OS keychain.
        import os
        expected = os.getenv("TARS_SECURITY_PIN", "")
        return bool(expected) and pin == expected
