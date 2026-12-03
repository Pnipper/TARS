"""Dual-Brain Router.

Modes
-----
AUTO    prefer cloud; fail over to local when the network or the cloud API is down.
ONLINE  force cloud; still fails over to local if the internet drops (with a notice).
LOCAL   hard lock to the local brain. Every turn is tagged ``private``.

Privacy guardrail
-----------------
Each ``Turn`` records which brain produced it and whether it is ``private``.
A turn is private when it was made under LOCAL mode or via an
"ask offline:" override. ``context_for("cloud")`` filters out every private
turn (user prompt AND reply), so switching back to ONLINE never uploads
anything said while locked local. The cloud isn't even told that private
turns existed. The local brain sees the full history.

Failover turns (cloud unreachable → local) are NOT private: the user didn't ask
for privacy; the network just dropped.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Literal

from ..config import Brain, BrainMode, Settings
from .persona import build_system_prompt
from .providers import ChatProvider, ProviderError

log = logging.getLogger("tars.router")


@dataclass
class Turn:
    role: Literal["user", "assistant"]
    content: str
    brain: Brain
    private: bool
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    ts: float = field(default_factory=time.time)


@dataclass
class RouteEvent:
    kind: Literal["brain", "delta", "notice", "done", "error"]
    text: str = ""
    brain: Brain | None = None
    private: bool = False


class BrainRouter:
    def __init__(self, cloud: ChatProvider, local: ChatProvider,
                 settings: Callable[[], Settings], is_online: Callable[[], bool]):
        self.providers: dict[Brain, ChatProvider] = {"cloud": cloud, "local": local}
        self._settings = settings
        self._is_online = is_online
        self.history: list[Turn] = []

    # ── routing plan ─────────────────────────────────────────
    @property
    def mode(self) -> BrainMode:
        return self._settings().mode

    def plan(self, override: Brain | None = None) -> tuple[list[Brain], bool]:
        """Return (ordered brains to try, private?)."""
        if override == "local":
            return ["local"], True
        if override == "cloud":
            return ["cloud"], False
        mode = self.mode
        if mode == "LOCAL":
            return ["local"], True
        if not self._is_online() or not self._cloud_configured():
            return ["local"], False          # failover, not private
        return ["cloud", "local"], False     # AUTO and ONLINE both fail over

    def _cloud_configured(self) -> bool:
        return bool(getattr(self.providers["cloud"], "api_key", True))

    # ── context assembly (privacy boundary lives here) ───────
    def context_for(self, brain: Brain, pending_user: Turn) -> list[dict]:
        s = self._settings()
        turns = [t for t in self.history if brain == "local" or not t.private]
        turns = turns[-s.history_limit:]
        msgs = [{"role": "system", "content": build_system_prompt(s.personality, brain)}]
        msgs += [{"role": t.role, "content": t.content} for t in turns]
        msgs.append({"role": "user", "content": pending_user.content})
        return msgs

    # ── main entry ───────────────────────────────────────────
    async def stream(self, prompt: str, override: Brain | None = None) -> AsyncIterator[RouteEvent]:
        brains, private = self.plan(override)
        if override == "cloud" and not self._is_online():
            yield RouteEvent("error", "Cloud brain is unreachable. Network is down.")
            return

        last_error = ""
        for i, brain in enumerate(brains):
            user_turn = Turn("user", prompt, brain, private)
            messages = self.context_for(brain, user_turn)
            if i > 0:
                yield RouteEvent("notice", f"Cloud link failed ({last_error}). Failing over to local brain.")
            yield RouteEvent("brain", brain=brain, private=private)

            parts: list[str] = []
            try:
                async for tok in self.providers[brain].stream(messages, temperature=self._temperature()):
                    parts.append(tok)
                    yield RouteEvent("delta", tok, brain=brain, private=private)
            except ProviderError as exc:
                last_error = str(exc)
                log.warning("brain %s failed: %s", brain, exc)
                if parts:   # failed mid-answer: keep what we have, don't re-ask another brain
                    text = "".join(parts) + " [link lost]"
                    self._commit(user_turn, text, brain, private)
                    yield RouteEvent("delta", " [link lost]", brain=brain, private=private)
                    yield RouteEvent("done", text, brain=brain, private=private)
                    return
                continue

            text = "".join(parts)
            self._commit(user_turn, text, brain, private)
            yield RouteEvent("done", text, brain=brain, private=private)
            return

        yield RouteEvent("error", f"No brain available. {last_error}".strip())

    def _commit(self, user_turn: Turn, reply: str, brain: Brain, private: bool) -> None:
        self.history.append(user_turn)
        self.history.append(Turn("assistant", reply, brain, private))
        cap = max(400, self._settings().history_limit * 4)
        if len(self.history) > cap:
            del self.history[: len(self.history) - cap]

    def _temperature(self) -> float:
        h = self._settings().personality.humor
        return round(0.4 + 0.5 * h / 100, 2)   # 0.4 … 0.9

    def clear(self) -> None:
        self.history.clear()

    async def aclose(self) -> None:
        for p in self.providers.values():
            await p.aclose()
