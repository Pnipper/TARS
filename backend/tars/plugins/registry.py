"""Discovers, starts and mediates plugins.

Plugins live in ``tars/plugins/builtin/<id>.py`` and expose ``PLUGIN = MyPlugin``.
Drop a new file there and add its id to ``settings.enabled_plugins``.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from typing import Any

from . import builtin
from .base import PluginContext, TarsPlugin, Tool

log = logging.getLogger("tars.plugins")


class PermissionDenied(PermissionError):
    pass


class PluginRegistry:
    def __init__(self) -> None:
        self.plugins: dict[str, TarsPlugin] = {}

    def discover(self) -> dict[str, type[TarsPlugin]]:
        found: dict[str, type[TarsPlugin]] = {}
        for mod in pkgutil.iter_modules(builtin.__path__):
            try:
                m = importlib.import_module(f"{builtin.__name__}.{mod.name}")
            except Exception:
                log.exception("failed to import plugin %s", mod.name)
                continue
            cls = getattr(m, "PLUGIN", None)
            if cls is not None:
                found[cls.id] = cls
        return found

    async def start(self, enabled: list[str], make_ctx) -> None:
        available = self.discover()
        for pid in enabled:
            cls = available.get(pid)
            if not cls:
                log.warning("plugin %s enabled but not found", pid)
                continue
            plugin = cls()
            try:
                await plugin.start(make_ctx(pid))
                self.plugins[pid] = plugin
                log.info("plugin %s: %s", pid, plugin.status)
            except Exception:
                log.exception("plugin %s failed to start", pid)

    async def stop(self) -> None:
        for p in self.plugins.values():
            try:
                await p.stop()
            except Exception:
                log.exception("plugin %s stop failed", p.id)

    async def dispatch(self, event: dict[str, Any]) -> None:
        for p in self.plugins.values():
            try:
                await p.on_event(event)
            except Exception:
                log.exception("plugin %s on_event failed", p.id)

    # ── tools ────────────────────────────────────────────────
    def all_tools(self, allowed: set[str] | None = None) -> list[Tool]:
        """Tools across plugins, optionally filtered by a permission allow-list
        (used to give each sub-agent least-privilege access)."""
        out = []
        for p in self.plugins.values():
            for t in p.tools():
                if allowed is None or t.permission in allowed:
                    out.append(t)
        return out

    async def call_tool(self, name: str, args: dict, ctx: PluginContext,
                        allowed: set[str] | None = None, caller: str = "TARS") -> Any:
        tool = next((t for t in self.all_tools() if t.name == name), None)
        if tool is None:
            raise KeyError(f"unknown tool {name}")
        if allowed is not None and tool.permission not in allowed:
            raise PermissionDenied(f"{caller} lacks permission {tool.permission}")
        if tool.impact == "high":
            text = tool.confirm_text(args) if tool.confirm_text else f"{name}({args})"
            ok = await ctx.confirm.request(f"{caller} REQUESTS: {name.upper()}", text,
                                           severity="danger", source=caller)
            if not ok:
                return {"status": "denied_by_user"}
        return await tool.handler(**args)

    def snapshot(self) -> list[dict]:
        return [p.snapshot() for p in self.plugins.values()]
