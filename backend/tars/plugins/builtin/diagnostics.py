"""Diagnostics — partially live in Phase 1 as the reference plugin.

Shows the full plugin contract: read-only tools, a high-impact tool that is
forced through the confirmation overlay by the registry, and a HUD panel fed
via ctx.card(). Phase 2 adds GPU (pynvml), S.M.A.R.T. (smartctl), fans/power
(LibreHardwareMonitor on Windows / lm-sensors on Linux), crash-log analysis,
DNS/latency tests.
"""
from __future__ import annotations

import asyncio

import psutil

from ..base import TarsPlugin, Tool

PROTECTED = {"system", "systemd", "launchd", "kernel_task", "wininit.exe", "csrss.exe",
             "services.exe", "lsass.exe", "smss.exe", "explorer.exe", "loginwindow"}


def _top(n: int = 8) -> list[dict]:
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        info = p.info
        procs.append({"pid": info["pid"], "name": info["name"] or "?",
                      "cpu": round(info["cpu_percent"] or 0.0, 1),
                      "mem": round(info["memory_percent"] or 0.0, 1)})
    procs.sort(key=lambda x: (x["cpu"], x["mem"]), reverse=True)
    return procs[:n]


class DiagnosticsPlugin(TarsPlugin):
    id = "diagnostics"
    title = "Diagnostics"
    tab = "DIAG"
    phase = 1
    permissions = {"system.read", "system.kill"}

    async def start(self, ctx):
        await super().start(ctx)
        for p in psutil.process_iter():          # prime per-process cpu counters
            try:
                p.cpu_percent(None)
            except psutil.Error:
                pass
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self._task.cancel()
        await super().stop()

    async def _loop(self):
        while True:
            await asyncio.sleep(3)
            top = await asyncio.to_thread(_top)
            self.ctx.card(self.id, top_processes=top)

    # ── tools ────────────────────────────────────────────────
    async def _top_processes(self, n: int = 8):
        return await asyncio.to_thread(_top, n)

    async def _kill_process(self, pid: int):
        p = psutil.Process(pid)
        name = p.name()
        if name.lower() in PROTECTED or pid in (0, 1):
            return {"status": "refused", "reason": f"{name} is a protected system process"}
        p.terminate()
        try:
            await asyncio.to_thread(p.wait, 5)
        except psutil.TimeoutExpired:
            p.kill()
        return {"status": "terminated", "pid": pid, "name": name}

    def tools(self):
        return [
            Tool("top_processes", "List the processes using the most CPU and memory.",
                 {"type": "object", "properties": {"n": {"type": "integer", "default": 8}}},
                 self._top_processes, permission="system.read", impact="read"),
            Tool("kill_process", "Terminate a process by PID.",
                 {"type": "object", "properties": {"pid": {"type": "integer"}}, "required": ["pid"]},
                 self._kill_process, permission="system.kill", impact="high",
                 confirm_text=lambda a: f"Terminate process PID {a.get('pid')}? Unsaved work in it will be lost."),
        ]

    async def ui_action(self, action, payload):
        if action == "kill":
            from ...app_state import STATE   # late import to avoid cycles
            return await STATE.plugins.call_tool("kill_process", {"pid": int(payload["pid"])},
                                                 self.ctx, caller="HUD")
        return await super().ui_action(action, payload)


PLUGIN = DiagnosticsPlugin
