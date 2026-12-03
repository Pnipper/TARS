"""Low-latency audio output.

A single 48 kHz float32 mono output stream fed from a dedicated thread in
20 ms blocks. Every queued item carries a *generation* number; ``flush()``
bumps the generation, so barge-in drops all pending audio within one block.
Live RMS levels are reported per block for the HUD waveform.

If PortAudio isn't available (headless box, CI), the player runs in
"virtual" mode and sleeps for the audio's duration, so timing and
state transitions still behave.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("tars.player")

RATE = 48000
BLOCK = 960  # 20 ms


@dataclass
class _Audio:
    gen: int
    samples: np.ndarray


@dataclass
class _Mark:
    gen: int
    cb: Callable[[], None]


class AudioPlayer:
    def __init__(self, on_level: Callable[[float], None]):
        self.on_level = on_level
        self._q: queue.Queue[_Audio | _Mark] = queue.Queue()
        self._gen = 0
        self._lock = threading.Lock()
        self._stream = None
        self.virtual = False
        try:
            import sounddevice as sd  # noqa: F401
            self._sd = sd
        except (ImportError, OSError) as exc:
            log.warning("audio output unavailable (%s); running in virtual mode", exc)
            self._sd = None
            self.virtual = True
        self._thread = threading.Thread(target=self._run, name="tars-audio", daemon=True)
        self._thread.start()

    # ── API (any thread) ─────────────────────────────────────
    @property
    def generation(self) -> int:
        return self._gen

    def push(self, samples: np.ndarray, gen: int) -> None:
        if samples.size:
            self._q.put(_Audio(gen, samples))

    def mark(self, cb: Callable[[], None], gen: int) -> None:
        """Call ``cb`` (on the audio thread) when playback reaches this point."""
        self._q.put(_Mark(gen, cb))

    def flush(self) -> int:
        with self._lock:
            self._gen += 1
            try:
                while True:
                    self._q.get_nowait()
            except queue.Empty:
                pass
            return self._gen

    def sync_generation(self, gen: int) -> None:
        with self._lock:
            self._gen = max(self._gen, gen)

    # ── audio thread ─────────────────────────────────────────
    def _open(self):
        if self._stream is None and self._sd is not None:
            try:
                self._stream = self._sd.OutputStream(samplerate=RATE, channels=1, dtype="float32",
                                                     latency="low", blocksize=BLOCK)
                self._stream.start()
            except Exception as exc:  # device busy / missing
                log.error("cannot open audio device: %s — virtual mode", exc)
                self._sd = None
                self.virtual = True
        return self._stream

    def _run(self) -> None:
        idle_reported = True
        level_tick = 0
        while True:
            try:
                item = self._q.get(timeout=0.15)
            except queue.Empty:
                if not idle_reported:
                    self.on_level(0.0)
                    idle_reported = True
                continue

            if item.gen != self._gen:
                continue
            if isinstance(item, _Mark):
                try:
                    item.cb()
                except Exception:
                    log.exception("mark callback failed")
                continue

            stream = self._open()
            data = item.samples
            for i in range(0, data.size, BLOCK):
                if item.gen != self._gen:
                    break
                block = data[i:i + BLOCK]
                if stream is not None:
                    try:
                        stream.write(block.reshape(-1, 1))
                    except Exception as exc:
                        log.warning("audio write failed: %s", exc)
                else:
                    time.sleep(block.size / RATE)
                level_tick += 1
                if level_tick % 2 == 0:   # ~25 Hz to the HUD
                    rms = float(np.sqrt(np.mean(block * block))) if block.size else 0.0
                    self.on_level(min(1.0, rms * 4.0))
                    idle_reported = False
