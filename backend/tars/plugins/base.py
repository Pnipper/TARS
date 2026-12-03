"""Plugin contract for every TARS module (STT/wake-word, Email, Diagnostics,
Home, Calendar, Sub-Agents...).

A plugin is a class with:

* identity:     ``id``, ``title``, ``tab`` (HUD tab it owns, or None)
* permissions:  the capability strings it needs. Sub-agents (Phase 4) only receive
                tools whose ``permission`` is in their own allow-list.
* tools:        LLM-callable functions (JSON-schema params). ``impact="high"``
                tools are automatically routed through the confirmation overlay
                by ``PluginRegistry.call_tool`` (the plugin can't skip it).
* lifecycle:    ``start(ctx)`` / ``stop()``
* events:       ``on_event`` receives every bus event (transcripts, pipeline...)
* UI:           ``ui_action`` handles button clicks from the plugin's HUD panel;
                ``snapshot`` returns the panel's current state.
"""
from __future__ import annotations

import logging
from abc import ABC
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from ..bus import Hub
    from ..confirm import ConfirmBroker
    from ..config import Env, Settings

Impact = Literal["read", "low", "high"]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict                                   # JSON schema
    handler: Callable[..., Awaitable[Any]]
    permission: str                                    # e.g. "email.read", "system.kill"
    impact: Impact = "read"
    confirm_text: Callable[[dict], str] | None = None  # builds the overlay text for high-impact calls

    def openai_schema(self) -> dict:
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


@dataclass
class PluginContext:
    env: "Env"
    hub: "Hub"
    confirm: "ConfirmBroker"
    settings: Callable[[], "Settings"]
    say: Callable[[str], None]               # speak a short line through the current voice
    data_dir: Any                            # pathlib.Path, plugin-private dir
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("tars.plugin"))
    # Voice input hooks (Phase 2). None when the core doesn't provide them.
    submit_text: Callable[[str, str], Awaitable[None]] | None = None   # (text, source) → conversation
    stop_speech: Callable[[], None] | None = None                       # barge-in
    set_listening: Callable[[bool], None] | None = None                 # pipeline LISTENING on/off

    def card(self, plugin_id: str, **data: Any) -> None:
        """Push an update to this plugin's HUD panel."""
        self.hub.emit("plugin.card", plugin=plugin_id, **data)

    def alert(self, text: str, level: str = "warn") -> None:
        self.hub.emit("notice", level=level, text=text)


class TarsPlugin(ABC):
    id: str = "plugin"
    title: str = "Plugin"
    tab: str | None = None
    phase: int = 2
    permissions: set[str] = set()

    def __init__(self) -> None:
        self.ctx: PluginContext | None = None
        self.status: str = "OFFLINE"

    async def start(self, ctx: PluginContext) -> None:
        self.ctx = ctx
        self.status = "READY"

    async def stop(self) -> None:
        self.status = "OFFLINE"

    def tools(self) -> list[Tool]:
        return []

    async def on_event(self, event: dict[str, Any]) -> None:
        return None

    async def ui_action(self, action: str, payload: dict[str, Any]) -> Any:
        raise NotImplementedError(f"{self.id} has no action {action!r}")

    def snapshot(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "tab": self.tab, "status": self.status,
                "phase": self.phase, "permissions": sorted(self.permissions),
                "tools": [t.name for t in self.tools()]}
