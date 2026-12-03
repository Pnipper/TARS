"""SpeechEngine — sentence queue → TTS driver → FX → player.

* Sentences are synthesized in order. Playback of sentence N overlaps
  synthesis of sentence N+1, so there are no gaps.
* Driver choice per sentence:
    - Fish Audio when: voice is a Fish voice, key configured, online, brain
      mode isn't LOCAL, the turn isn't private, and Fish isn't cooling down.
    - Otherwise the offline voice (Piper). Private text NEVER goes to a
      cloud TTS engine.
    - If Fish errors before producing audio, the same sentence is retried on
      Piper and Fish is benched for 30 s.
* ``stop()`` (barge-in) drops everything queued, in synthesis or in the
  player within ~20 ms.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..bus import Hub
from ..config import Env, Settings, VoiceProfile
from .fish import FishAudioTTS
from .fx import VoiceFX
from .piper import PiperTTS
from .player import RATE, AudioPlayer
from .text import clean_for_speech
from .tts_base import TTSDriver, TTSError

log = logging.getLogger("tars.speech")

FISH_COOLDOWN_S = 30.0


@dataclass
class _Say:
    gen: int
    text: str
    private: bool
    voice_id: str | None = None


@dataclass
class _EndMark:
    gen: int
    cb: Callable[[], None] = field(default=lambda: None)


class SpeechEngine:
    def __init__(self, env: Env, hub: Hub, settings: Callable[[], Settings],
                 is_online: Callable[[], bool],
                 on_speaking: Callable[[], None], on_idle: Callable[[], None]):
        self.env = env
        self.hub = hub
        self._settings = settings
        self._is_online = is_online
        self._on_speaking = on_speaking
        self._on_idle = on_idle
        self.fish = FishAudioTTS(env)
        self.piper = PiperTTS(env)
        self.drivers: dict[str, TTSDriver] = {"fish": self.fish, "piper": self.piper}
        self.player = AudioPlayer(on_level=lambda lv: hub.emit("audio.level", source="tars", level=round(lv, 3)))
        self._q: asyncio.Queue[_Say | _EndMark] = asyncio.Queue()
        self._gen = 0
        self._fish_bench_until = 0.0
        self._task: asyncio.Task | None = None
        self.last_engine: str | None = None
        self._warned_no_engine = False

    # ── public API ───────────────────────────────────────────
    def start(self) -> None:
        self._task = asyncio.create_task(self._worker())

    def say(self, text: str, private: bool, voice_id: str | None = None) -> None:
        self._q.put_nowait(_Say(self._gen, text, private, voice_id))

    def end_turn(self) -> None:
        """Queue a marker; when playback reaches it the pipeline returns to idle."""
        gen = self._gen
        loop = asyncio.get_running_loop()

        def _done() -> None:
            if gen == self._gen:
                loop.call_soon_threadsafe(self._on_idle)
        self._q.put_nowait(_EndMark(gen, _done))

    def stop(self) -> None:
        """Barge-in: kill everything queued, synthesizing or playing."""
        self._gen = self.player.flush()
        while not self._q.empty():
            self._q.get_nowait()

    def status(self) -> dict:
        s = self._settings()
        return {
            "fish_configured": self.fish.available(),
            "piper_configured": self.piper.available(),
            "fish_benched": time.monotonic() < self._fish_bench_until,
            "virtual_audio": self.player.virtual,
            "last_engine": self.last_engine,
            "active_voice_id": s.active_voice_id,
        }

    # ── driver selection ─────────────────────────────────────
    def _fish_allowed(self, private: bool) -> bool:
        s = self._settings()
        return (self.fish.available() and not private and s.mode != "LOCAL"
                and self._is_online() and time.monotonic() >= self._fish_bench_until)

    def _candidates(self, voice: VoiceProfile, private: bool) -> list[tuple[TTSDriver, VoiceProfile]]:
        s = self._settings()
        offline_voice = s.voice(s.offline_voice_id) or VoiceProfile(id="_piper", name="LOCAL", engine="piper")
        out: list[tuple[TTSDriver, VoiceProfile]] = []
        if voice.engine == "fish":
            if self._fish_allowed(private):
                out.append((self.fish, voice))
            if self.piper.available():
                out.append((self.piper, offline_voice if offline_voice.engine == "piper" else voice))
        else:
            if self.piper.available():
                out.append((self.piper, voice))
            elif self._fish_allowed(private):
                fish_voice = next((v for v in s.voices if v.engine == "fish"), None)
                if fish_voice:
                    out.append((self.fish, fish_voice))
        return out

    # ── worker ───────────────────────────────────────────────
    async def _worker(self) -> None:
        while True:
            item = await self._q.get()
            if item.gen != self._gen:
                continue
            if isinstance(item, _EndMark):
                self.player.mark(item.cb, item.gen)
                continue
            try:
                await self._speak(item)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("speech failed")

    async def _speak(self, item: _Say) -> None:
        s = self._settings()
        if not s.speak_replies:
            return
        text = clean_for_speech(item.text)
        if not text:
            return
        voice = s.voice(item.voice_id or s.active_voice_id) or s.voices[0]
        candidates = self._candidates(voice, item.private)
        if not candidates:
            if not self._warned_no_engine:
                self._warned_no_engine = True
                why = ("LOCAL mode blocks Fish Audio" if s.mode == "LOCAL" or item.private
                       else "Fish Audio unavailable")
                self.hub.emit("notice", level="warn",
                              text=f"No usable voice: {why}, and Piper (offline voice) isn't configured.")
            return

        for driver, v in candidates:
            produced = False
            fx = VoiceFX(driver.sample_rate(v), RATE, v.pitch, v.volume, v.radio_fx)
            speed = v.speed / v.pitch   # pitch-resample speeds audio up by `pitch`; compensate
            try:
                async for pcm in driver.synthesize(text, v, speed):
                    if item.gen != self._gen:
                        return
                    samples = fx.process(pcm)
                    if not produced:
                        produced = True
                        self._warned_no_engine = False
                        if self.last_engine != driver.name:
                            self.last_engine = driver.name
                            self.hub.emit("voice.engine", engine=driver.name, voice=v.name)
                        self._on_speaking()
                    self.player.push(samples, item.gen)
                return
            except TTSError as exc:
                log.warning("%s TTS failed: %s", driver.name, exc)
                if driver is self.fish:
                    self._fish_bench_until = time.monotonic() + FISH_COOLDOWN_S
                    self.hub.emit("notice", level="warn",
                                  text=f"Fish Audio failed; using local voice for {int(FISH_COOLDOWN_S)}s.")
                if produced:
                    return   # don't repeat half a sentence in another voice

    async def aclose(self) -> None:
        if self._task:
            self._task.cancel()
        await self.fish.aclose()
