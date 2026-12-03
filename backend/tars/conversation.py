"""Conversation orchestrator: one entry point for every utterance.

text (typed now, spoken from Phase 2)
  → local command parser (never leaves the machine)
  → BrainRouter.stream()  → HUD chat deltas
                           → SentenceChunker → SpeechEngine (sentence-by-sentence)
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from difflib import get_close_matches
from typing import TYPE_CHECKING

from .brain.commands import parse
from .config import Brain
from .voice.text import SentenceChunker

if TYPE_CHECKING:
    from .app_state import Core

log = logging.getLogger("tars.conversation")

MODE_ACKS = {
    "LOCAL": "Local brain engaged. Air-gapped. Nothing leaves this machine.",
    "ONLINE": "Cloud brain online.",
    "AUTO": "Auto routing. Cloud when available, local as backup.",
}


class Conversation:
    def __init__(self, core: "Core"):
        self.core = core
        self._task: asyncio.Task | None = None

    # ── entry ────────────────────────────────────────────────
    async def handle_text(self, text: str, source: str = "text") -> None:
        text = text.strip()
        if not text:
            return
        cmd = parse(text)
        c = self.core

        if cmd.kind == "none":
            await self.start_turn(text, None, source)
            return
        if cmd.kind == "override":
            await self.start_turn(cmd.remainder, cmd.args["brain"], source)
            return

        c.hub.emit("chat.command", text=text, source=source)
        if cmd.kind == "stop":
            self.stop()
        elif cmd.kind == "mute":
            c.update_settings({"mic_muted": True})
            self.ack("Mic muted.")
        elif cmd.kind == "unmute":
            c.update_settings({"mic_muted": False})
            self.ack("Listening.")
        elif cmd.kind == "set_mode":
            c.set_mode(cmd.args["mode"])
        elif cmd.kind == "voice_offline":
            c.update_settings({"active_voice_id": c.settings.offline_voice_id})
            self.ack("Switched to my offline voice.")
        elif cmd.kind == "voice_next":
            voices = c.settings.voices
            ids = [v.id for v in voices]
            cur = ids.index(c.settings.active_voice_id) if c.settings.active_voice_id in ids else -1
            nxt = voices[(cur + 1) % len(voices)]
            c.update_settings({"active_voice_id": nxt.id})
            self.ack(f"Voice set to {nxt.name}.")
        elif cmd.kind == "voice_select":
            names = {v.name.lower(): v for v in c.settings.voices}
            match = get_close_matches(cmd.args["name"].lower(), list(names), n=1, cutoff=0.3)
            if match:
                v = names[match[0]]
                c.update_settings({"active_voice_id": v.id})
                self.ack(f"Voice set to {v.name}.")
            else:
                self.ack(f"I don't have a voice called {cmd.args['name']}.")
        elif cmd.kind == "set_dial":
            dial, value = cmd.args["dial"], cmd.args["value"]
            c.update_settings({"personality": {dial: value}})
            self.ack(f"{dial.capitalize()} setting {value} percent." +
                     (" Self-destruct sequence in T minus ten." if dial == "humor" and value >= 95 else ""))

    def ack(self, text: str) -> None:
        """Short system line: shown on HUD and spoken (privately if in LOCAL mode)."""
        c = self.core
        c.hub.emit("chat.system", text=text)
        c.speech.say(text, private=c.settings.mode == "LOCAL")
        c.speech.end_turn()

    # ── turns ────────────────────────────────────────────────
    async def start_turn(self, prompt: str, override: Brain | None, source: str = "text") -> None:
        self.stop()   # new input barges in on whatever TARS was doing
        turn_id = uuid.uuid4().hex[:10]
        self.core.hub.emit("chat.user", id=turn_id, text=prompt, source=source, override=override)
        self._task = asyncio.create_task(self._run(turn_id, prompt, override))

    def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
        self.core.speech.stop()
        self.core.pipeline.idle()

    async def _run(self, turn_id: str, prompt: str, override: Brain | None) -> None:
        c = self.core
        chunker = SentenceChunker()
        private = False
        try:
            async for ev in c.router.stream(prompt, override):
                if ev.kind == "brain":
                    private = ev.private
                    c.pipeline.thinking(ev.brain)
                    c.hub.emit("chat.start", id=turn_id, brain=ev.brain, private=ev.private)
                elif ev.kind == "delta":
                    c.hub.emit("chat.delta", id=turn_id, text=ev.text)
                    for sentence in chunker.feed(ev.text):
                        c.speech.say(sentence, private)
                elif ev.kind == "notice":
                    c.hub.emit("notice", level="warn", text=ev.text)
                elif ev.kind == "error":
                    c.hub.emit("chat.error", id=turn_id, text=ev.text)
                    c.speech.say(ev.text, private=True)
                elif ev.kind == "done":
                    c.hub.emit("chat.done", id=turn_id, brain=ev.brain, private=ev.private)
            for sentence in chunker.flush():
                c.speech.say(sentence, private)
            c.speech.end_turn()
        except asyncio.CancelledError:
            c.hub.emit("chat.done", id=turn_id, interrupted=True)
            raise
        except Exception as exc:
            log.exception("turn failed")
            c.hub.emit("chat.error", id=turn_id, text=f"Internal error: {exc}")
            c.pipeline.idle()
