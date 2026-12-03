"""Lightweight header vitals (CPU / RAM / temp / net throughput), 1 Hz.

The full DIAG module (GPU, S.M.A.R.T., fans, process control, logs) arrives
as the ``diagnostics`` plugin; this just feeds the header tickers.
"""
from __future__ import annotations

import asyncio
import time

import psutil

from .bus import Hub


def _cpu_temp() -> float | None:
    fn = getattr(psutil, "sensors_temperatures", None)   # Linux/FreeBSD only
    if not fn:
        return None
    try:
        temps = fn()
    except Exception:
        return None
    for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
        if temps.get(key):
            return round(max(t.current for t in temps[key]), 1)
    for entries in temps.values():
        if entries:
            return round(entries[0].current, 1)
    return None


class Telemetry:
    def __init__(self, hub: Hub, interval: float = 1.0):
        self.hub = hub
        self.interval = interval
        self.last: dict = {}
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        psutil.cpu_percent(None)
        prev = psutil.net_io_counters()
        prev_t = time.monotonic()
        while True:
            await asyncio.sleep(self.interval)
            now = psutil.net_io_counters()
            t = time.monotonic()
            dt = max(1e-3, t - prev_t)
            vm = psutil.virtual_memory()
            self.last = {
                "cpu": round(psutil.cpu_percent(None), 1),
                "ram": round(vm.percent, 1),
                "ram_used_gb": round(vm.used / 2**30, 1),
                "ram_total_gb": round(vm.total / 2**30, 1),
                "temp": await asyncio.to_thread(_cpu_temp),
                "net_down_kbps": round((now.bytes_recv - prev.bytes_recv) / dt / 1024, 1),
                "net_up_kbps": round((now.bytes_sent - prev.bytes_sent) / dt / 1024, 1),
            }
            prev, prev_t = now, t
            self.hub.emit("telemetry", **self.last)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
