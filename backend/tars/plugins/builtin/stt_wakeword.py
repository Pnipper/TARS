"""PHASE 2 — Voice input: mic, wake phrase, push-to-talk, follow-up, barge-in,
spoken confirm/cancel. Everything runs on this machine.

  * Mic capture: sounddevice, 16 kHz mono, 32 ms frames (``voice/stt/backends.py``).
  * VAD: silero-vad ONNX when available, energy detector otherwise.
  * Wake: "Hey TARS ..." recognised by Whisper (default), or an openWakeWord
    model file (TARS_WAKEWORD_MODEL), or push-to-talk only.
  * STT: faster-whisper (TARS_STT_MODEL, default small.en, int8).
  * Follow-up window: after a spoken reply to a spoken question, listen for
    ``follow_up_s`` seconds without the wake word.
  * Barge-in (opt-in, needs a headset): speaking while TARS talks stops it.
  * Spoken "confirm" / "cancel" answers an open confirmation overlay
    (never one that needs a PIN).
  * settings.mic_muted is a hard kill-switch: the mic stream is closed.

HUD events: ``voice.state`` {state, text} and ``audio.level`` (source="mic").
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..base import TarsPlugin

log = logging.getLogger("tars.plugin.stt_wakeword")

SETUP_HINT = "pip install -r backend/requirements-voice.txt"


class SttWakeWordPlugin(TarsPlugin):
    id = "stt_wakeword"
    title = "Voice Input"
    tab = None
    phase = 2
    permissions = {"audio.mic"}

    def __init__(self) -> None:
        super().__init__()
        self.engine = None
        self.mic = None
        self.transcriber = None
        self.wake_model = None
        self._mic_task: asyncio.Task | None = None
        self._pipeline = "STANDBY"
        self._last_source: str | None = None
        self._confirms: dict[str, dict] = {}
        self._missing: list[str] = []
        self._device_spec = ""
        self._start_task: asyncio.Task | None = None
        self._applying = asyncio.Lock()

    # ── lifecycle ────────────────────────────────────────────
    async def start(self, ctx) -> None:
        await super().start(ctx)
        from ...voice.stt.backends import missing_packages
        self._missing = missing_packages()
        if self._missing:
            self.status = "NEEDS SETUP"
            log.info("voice input disabled, missing: %s", ", ".join(self._missing))
            self._state("off", f"Voice input needs: {SETUP_HINT}")
            return
        self._build()
        # Opening the mic may download the Whisper model on first run; don't hold up TARS startup.
        self._start_task = asyncio.create_task(self._apply())

    async def stop(self) -> None:
        if self._start_task and not self._start_task.done():
            self._start_task.cancel()
        await self._close_mic()
        await super().stop()

    def _build(self) -> None:
        from ...voice.stt import Callbacks, EngineConfig, VoiceInputEngine
        from ...voice.stt.backends import WakeWordModel, WhisperTranscriber
        from ...voice.stt.vad import load_vad

        env = self.ctx.env
        self.transcriber = WhisperTranscriber(env.stt_model, env.stt_device, env.stt_compute)
        if env.wakeword_model:
            try:
                self.wake_model = WakeWordModel(env.wakeword_model, lambda: self._vi().wake_threshold)
            except Exception as exc:
                log.warning("wake-word model %s unavailable: %s", env.wakeword_model, exc)
                self.ctx.alert(f"Wake-word model failed to load ({exc}). Using the spoken wake phrase.")

        def config() -> EngineConfig:
            vi = self._vi()
            mode = vi.wake_mode
            if mode == "model" and self.wake_model is None:
                mode = "phrase"
            return EngineConfig(wake_mode=mode, wake_words=vi.wake_words or ["tars"],
                                command_window_s=vi.command_window_s, follow_up_s=vi.follow_up_s,
                                barge_in=vi.barge_in, vad_threshold=vi.vad_threshold,
                                end_silence_ms=vi.end_silence_ms)

        self.engine = VoiceInputEngine(
            config, load_vad(env.vad_model), self.transcriber,
            Callbacks(command=self._on_command, confirm=self._on_confirm, barge_in=self._on_barge_in,
                      state=self._state, listening=self._listening),
            wake_detector=self.wake_model)

    def _vi(self):
        return self.ctx.settings().voice_input

    # ── mic on/off follows settings ──────────────────────────
    async def _apply(self) -> None:
        if self.engine is None:
            return
        async with self._applying:
            s = self.ctx.settings()
            want = s.voice_input.enabled and not s.mic_muted
            if want and self.mic is not None and s.voice_input.input_device != self._device_spec:
                await self._close_mic()          # microphone changed: reopen on the new one
            if want and self.mic is None:
                await self._open_mic()
            elif not want and self.mic is not None:
                await self._close_mic()
                self.status = "MUTED" if s.mic_muted else "OFF"
                self._state("off")

    async def _open_mic(self) -> None:
        from ...voice.stt.backends import MicStream, resolve_device
        if not self.transcriber.loaded:
            self.status = "LOADING"
            self._state("loading", f"Loading speech model ({self.ctx.env.stt_model})…")
            try:
                await self.transcriber.load()
            except Exception as exc:
                log.exception("speech model failed to load")
                self.status = "ERROR"
                self._state("error", "Speech model failed to load")
                self.ctx.alert(f"Voice input: speech model failed to load ({exc}).", "error")
                return
        try:
            self._device_spec = self._vi().input_device
            self.mic = MicStream(resolve_device(self._device_spec),
                                 on_level=lambda lv: self.ctx.hub.emit("audio.level", source="mic",
                                                                       level=round(lv, 3)))
            self.mic.start()
        except Exception as exc:
            log.exception("mic failed to open")
            self.mic = None
            self.status = "ERROR"
            self._state("error", "Microphone unavailable")
            self.ctx.alert(f"Voice input: microphone unavailable ({exc}).", "error")
            return
        self.engine.speaking = self._pipeline == "SPEAKING"
        self.engine.confirm_pending = bool(self._confirms)
        self.engine.start()
        self._mic_task = asyncio.create_task(self._pump())
        self.status = "READY"

    async def _close_mic(self) -> None:
        if self._mic_task:
            self._mic_task.cancel()
            try:
                await self._mic_task
            except (asyncio.CancelledError, Exception):
                pass
            self._mic_task = None
        if self.mic is not None:
            self.mic.stop()
            self.mic = None
        if self.engine is not None:
            await self.engine.stop()
            self._listening(False)

    async def _pump(self) -> None:
        try:
            async for frame in self.mic.frames():
                await self.engine.feed(frame)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("voice input loop crashed")
            self.status = "ERROR"
            self._state("error", "Voice input stopped")

    # ── engine callbacks ─────────────────────────────────────
    async def _on_command(self, text: str) -> None:
        if self.ctx.submit_text:
            await self.ctx.submit_text(text, "voice")

    def _on_confirm(self, approved: bool) -> None:
        if not self._confirms:
            return
        cid = next(reversed(self._confirms))
        self.ctx.confirm.respond(cid, approved)

    def _on_barge_in(self) -> None:
        if self.ctx.stop_speech:
            self.ctx.stop_speech()

    def _listening(self, on: bool) -> None:
        if self.ctx and self.ctx.set_listening:
            self.ctx.set_listening(on)

    def _state(self, state: str, text: str = "") -> None:
        if self.ctx:
            self.ctx.hub.emit("voice.state", state=state, text=text)

    # ── bus events ───────────────────────────────────────────
    async def on_event(self, event: dict[str, Any]) -> None:
        t = event.get("type")
        if t == "settings":
            await self._apply()
        elif t == "chat.user":
            self._last_source = event.get("source")
        elif t == "pipeline":
            prev, self._pipeline = self._pipeline, event.get("state", "STANDBY")
            if self.engine is None:
                return
            self.engine.speaking = self._pipeline == "SPEAKING"
            if (prev == "SPEAKING" and self._pipeline in ("STANDBY", "MUTED")
                    and self._last_source == "voice" and self.mic is not None):
                self.engine.arm(self._vi().follow_up_s)
        elif t == "confirm.request":
            if not event.get("require_pin"):
                self._confirms[event["id"]] = event
                if self.engine is not None:
                    self.engine.confirm_pending = True
        elif t == "confirm.resolved":
            self._confirms.pop(event.get("id"), None)
            if self.engine is not None:
                self.engine.confirm_pending = bool(self._confirms)

    # ── HUD actions ──────────────────────────────────────────
    async def ui_action(self, action: str, payload: dict[str, Any]) -> Any:
        if action == "ptt":
            if self.engine is None:
                return {"error": f"Voice input isn't set up. Run: {SETUP_HINT}"}
            if self.ctx.settings().mic_muted:
                self.ctx.alert("Mic is muted. Unmute it to talk to TARS.", "info")
                return {"listening": False}
            if self.mic is None:
                await self._apply()
            if self._pipeline in ("SPEAKING", "THINKING") and self.ctx.stop_speech:
                self.ctx.stop_speech()        # pressing the hotkey interrupts TARS
                self.engine.speaking = False
            return {"listening": self.engine.toggle_ptt()}
        if action == "devices":
            from ...voice.stt.backends import list_input_devices
            return {"devices": list_input_devices()}
        if action == "status":
            return self.snapshot()
        return await super().ui_action(action, payload)

    def snapshot(self) -> dict[str, Any]:
        snap = super().snapshot()
        snap.update({"missing": self._missing,
                     "vad": getattr(getattr(self.engine, "vad", None), "name", None),
                     "wake_model": bool(self.wake_model),
                     "stt_model": self.ctx.env.stt_model if self.ctx else None})
        return snap


PLUGIN = SttWakeWordPlugin
