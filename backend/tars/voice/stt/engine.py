"""The listening state machine. Hardware-free so it can be unit-tested:
frames go in, decisions come out through callbacks.

    mic frames ─► VAD ─► segmenter ─► (worth transcribing?) ─► Whisper ─► decide
                                                                         ├─ spoken confirm/cancel
                                                                         ├─ command (armed)
                                                                         ├─ "hey TARS <command>"
                                                                         └─ "hey TARS" alone → arm

"Armed" means the next utterance is a command without needing the wake word.
TARS is armed by: the wake phrase on its own, the wake-word model, push-to-talk,
the follow-up window after a spoken reply, and barge-in.

While TARS is speaking, mic audio is ignored (its own voice would trigger it)
unless barge-in is on, which assumes a headset or good echo cancellation.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import numpy as np

from .phrases import is_noise, parse_confirm, strip_wake
from .vad import FRAME, SAMPLE_RATE

log = logging.getLogger("tars.stt")

FRAME_S = FRAME / SAMPLE_RATE      # 0.032 s


@dataclass
class EngineConfig:
    wake_mode: str = "phrase"            # phrase | model | ptt
    wake_words: list[str] = field(default_factory=lambda: ["tars"])
    command_window_s: float = 6.0
    follow_up_s: float = 6.0
    barge_in: bool = False
    vad_threshold: float = 0.5
    end_silence_ms: int = 700
    min_speech_ms: int = 250
    max_utterance_s: float = 15.0
    start_frames: int = 3                # ~96 ms of speech before a segment opens
    preroll_frames: int = 10             # ~320 ms of audio kept from before speech started


@dataclass
class Callbacks:
    command: Callable[[str], Awaitable[None] | None]
    confirm: Callable[[bool], None]
    barge_in: Callable[[], None]
    state: Callable[[str, str], None]    # (state, text) → HUD
    listening: Callable[[bool], None]    # pipeline LISTENING on/off


class VoiceInputEngine:
    def __init__(self, config: Callable[[], EngineConfig], vad: Callable[[np.ndarray], float],
                 transcribe: Callable[[np.ndarray], Awaitable[str]], callbacks: Callbacks,
                 wake_detector: Callable[[np.ndarray], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._config = config
        self.vad = vad
        self.transcribe = transcribe
        self.cb = callbacks
        self.wake_detector = wake_detector
        self.clock = clock

        self.speaking = False              # TARS is talking (pipeline SPEAKING)
        self.confirm_pending = False       # a confirmation overlay is open
        self.armed_until: float | None = None

        cfg = config()
        self._preroll: deque[np.ndarray] = deque(maxlen=cfg.preroll_frames)
        self._in_speech = False
        self._start_run = 0
        self._silence = 0
        self._speech_frames = 0
        self._buf: list[np.ndarray] = []
        self._seg_armed = False
        self._seg_signalled = False
        self._segments: asyncio.Queue[tuple[np.ndarray, bool]] = asyncio.Queue(maxsize=4)
        self._worker: asyncio.Task | None = None
        self._state = "idle"

    # ── control ──────────────────────────────────────────────
    def start(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work())
        self._emit("idle")

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
            self._worker = None
        self._reset_segment()
        self.armed_until = None

    def arm(self, seconds: float) -> None:
        """Treat speech in the next ``seconds`` as a command (no wake word)."""
        if seconds <= 0:
            return
        self.armed_until = self.clock() + seconds
        self._emit("listening")

    def disarm(self) -> None:
        self.armed_until = None
        if not self._in_speech:
            self._emit("idle")

    def toggle_ptt(self) -> bool:
        """Push-to-talk hotkey. Returns True if now listening."""
        if self.is_armed() or self._seg_armed:
            self.disarm()
            self._reset_segment()
            self.cb.listening(False)
            return False
        if self._in_speech:                  # already talking: this sentence is the command
            self._seg_armed = True
            if not self._seg_signalled:
                self._seg_signalled = True
                self.cb.listening(True)
                self._emit("capturing")
            return True
        self.arm(self.cfg.command_window_s)
        return True

    @property
    def cfg(self) -> EngineConfig:
        return self._config()

    def is_armed(self, at: float | None = None) -> bool:
        at = self.clock() if at is None else at
        return self.armed_until is not None and at <= self.armed_until

    # ── audio in ─────────────────────────────────────────────
    async def feed(self, frame: np.ndarray) -> None:
        cfg = self.cfg
        now = self.clock()

        if self.armed_until is not None and now > self.armed_until and not self._in_speech:
            self.armed_until = None
            self._emit("idle")

        if self.speaking and not cfg.barge_in:
            if self._in_speech:
                self._reset_segment()
            self._preroll.clear()
            return

        if (cfg.wake_mode == "model" and self.wake_detector is not None
                and not self._in_speech and not self.is_armed(now)):
            try:
                if self.wake_detector(frame):
                    self.arm(cfg.command_window_s)
            except Exception:
                log.exception("wake-word model failed")

        prob = self.vad(frame)
        speech = prob >= cfg.vad_threshold

        if not self._in_speech:
            self._preroll.append(frame)
            self._start_run = self._start_run + 1 if speech else 0
            if self._start_run >= cfg.start_frames:
                self._open_segment(now)
            return

        self._buf.append(frame)
        if speech:
            self._speech_frames += 1
        self._silence = 0 if prob >= cfg.vad_threshold * 0.7 else self._silence + 1
        too_long = len(self._buf) * FRAME_S >= cfg.max_utterance_s
        if self._silence * FRAME_S * 1000 >= cfg.end_silence_ms or too_long:
            self._close_segment()

    def _open_segment(self, now: float) -> None:
        cfg = self.cfg
        self._in_speech = True
        self._silence = 0
        self._speech_frames = cfg.start_frames
        self._buf = list(self._preroll)
        self._preroll.clear()
        self._seg_armed = self.is_armed(now)
        if self.speaking and cfg.barge_in:
            self.cb.barge_in()
            self._seg_armed = True
        self._seg_signalled = self._seg_armed or self.confirm_pending
        if self._seg_signalled:
            self.cb.listening(True)
            self._emit("capturing")

    def _close_segment(self) -> None:
        cfg = self.cfg
        frames, armed, signalled = self._buf, self._seg_armed, self._seg_signalled
        speech_ms = self._speech_frames * FRAME_S * 1000
        self._reset_segment()
        wanted = armed or self.confirm_pending or cfg.wake_mode == "phrase"
        if speech_ms < cfg.min_speech_ms or not wanted:
            if signalled:
                self.cb.listening(False)
                self._emit("listening" if self.is_armed() else "idle")
            return
        if armed:
            self.armed_until = None          # this utterance uses up the window
        audio = np.concatenate(frames).astype(np.float32, copy=False)
        try:
            self._segments.put_nowait((audio, armed))
        except asyncio.QueueFull:
            log.warning("voice: dropping an utterance, transcriber is behind")

    def _reset_segment(self) -> None:
        self._in_speech = False
        self._start_run = 0
        self._silence = 0
        self._speech_frames = 0
        self._buf = []
        self._seg_armed = False
        self._seg_signalled = False

    # ── transcription worker ────────────────────────────────
    async def _work(self) -> None:
        while True:
            audio, armed = await self._segments.get()
            try:
                await self._process(audio, armed)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("voice: transcription failed")
                self.cb.listening(False)
                self._emit("error", "Transcription failed")

    async def drain(self) -> None:
        """Process queued utterances now (tests)."""
        while not self._segments.empty():
            audio, armed = self._segments.get_nowait()
            await self._process(audio, armed)

    async def _process(self, audio: np.ndarray, armed: bool) -> None:
        cfg = self.cfg
        signal = armed or self.confirm_pending
        if signal:
            self._emit("transcribing")
        text = (await self.transcribe(audio)).strip()
        if signal:
            self.cb.listening(False)

        if not text or is_noise(text):
            self._emit("listening" if self.is_armed() else "idle")
            return

        if self.confirm_pending:
            decision = parse_confirm(text)
            if decision is not None:
                self._emit("heard", text)
                self.cb.confirm(decision)
                return

        if armed:
            await self._command(strip_wake(text, cfg.wake_words) or text)
            return

        rest = strip_wake(text, cfg.wake_words) if cfg.wake_mode == "phrase" else None
        if rest is None:
            self._emit("listening" if self.is_armed() else "idle")
            return
        if rest:
            await self._command(rest)
        else:
            self.arm(cfg.command_window_s)   # "Hey TARS." → wait for the command

    async def _command(self, text: str) -> None:
        self._emit("heard", text)
        result = self.cb.command(text)
        if asyncio.iscoroutine(result):
            await result

    def _emit(self, state: str, text: str = "") -> None:
        if state == self._state and not text:
            return
        self._state = state
        self.cb.state(state, text)
