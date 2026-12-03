"""Core: wires every service together. One instance per process (``STATE``)."""
from __future__ import annotations

import asyncio
import logging

from .brain.providers import ChatProvider
from .brain.router import BrainRouter
from .bus import Hub
from .config import BrainMode, Env, Settings, SettingsStore
from .confirm import ConfirmBroker
from .conversation import MODE_ACKS, Conversation
from .net import NetMonitor
from .pipeline import Pipeline
from .plugins import PluginContext, PluginRegistry
from .telemetry import Telemetry
from .voice.speech import SpeechEngine

log = logging.getLogger("tars.core")

STATE: "Core | None" = None


class Core:
    def __init__(self, env: Env | None = None):
        self.env = env or Env()
        self.env.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = SettingsStore(self.env.data_dir / "settings.json")
        self.hub = Hub()

        cloud = ChatProvider("cloud", self.env.cloud_base_url, self.env.cloud_api_key, self.env.cloud_model)
        local = ChatProvider("local", self.env.local_base_url, self.env.local_api_key, self.env.local_model,
                             read_timeout=300.0)
        self.net = NetMonitor(self.hub, cloud, local, local_locked=lambda: self.settings.mode == "LOCAL")
        self.router = BrainRouter(cloud, local, settings=lambda: self.settings, is_online=lambda: self.net.online)
        self.pipeline = Pipeline(self.hub, lambda: self.settings)
        self.speech = SpeechEngine(self.env, self.hub, lambda: self.settings, lambda: self.net.online,
                                   on_speaking=self.pipeline.speaking, on_idle=self.pipeline.idle)
        self.confirm = ConfirmBroker(self.hub)
        self.telemetry = Telemetry(self.hub)
        self.plugins = PluginRegistry()
        self.conversation = Conversation(self)

    @property
    def settings(self) -> Settings:
        return self.store.settings

    # ── lifecycle ────────────────────────────────────────────
    async def start(self) -> None:
        global STATE
        STATE = self
        self.hub.bind_loop(asyncio.get_running_loop())
        await self.net.check()
        self.net.start()
        self.speech.start()
        self.telemetry.start()
        self.hub.subscribe(self.plugins.dispatch)
        await self.plugins.start(self.settings.enabled_plugins, self._plugin_ctx)
        self.pipeline.idle()
        log.info("TARS core online. mode=%s net=%s speech=%s", self.settings.mode,
                 self.net.snapshot(), self.speech.status())

    async def stop(self) -> None:
        await self.plugins.stop()
        await self.telemetry.stop()
        await self.net.stop()
        await self.speech.aclose()
        await self.router.aclose()

    def _plugin_ctx(self, plugin_id: str) -> PluginContext:
        d = self.env.data_dir / "plugins" / plugin_id
        d.mkdir(parents=True, exist_ok=True)

        def say(text: str) -> None:
            self.speech.say(text, private=self.settings.mode == "LOCAL")
            self.speech.end_turn()
        return PluginContext(env=self.env, hub=self.hub, confirm=self.confirm, settings=lambda: self.settings,
                             say=say, data_dir=d, log=logging.getLogger(f"tars.plugin.{plugin_id}"),
                             submit_text=self.conversation.handle_text, stop_speech=self.conversation.stop,
                             set_listening=self.pipeline.listening)

    # ── mutations ────────────────────────────────────────────
    def update_settings(self, patch: dict) -> Settings:
        s = self.store.patch(patch)
        self.hub.emit("settings", settings=self.public_settings())
        if "mic_muted" in patch and self.pipeline.state in ("STANDBY", "MUTED"):
            self.pipeline.idle()   # re-evaluates STANDBY ↔ MUTED
        return s

    def set_mode(self, mode: BrainMode, announce: bool = True) -> None:
        if mode == self.settings.mode:
            if announce:
                self.conversation.ack(MODE_ACKS[mode])
            return
        self.update_settings({"mode": mode})
        self.net.poke()
        if announce:
            self.conversation.ack(MODE_ACKS[mode])

    # ── views ────────────────────────────────────────────────
    def public_settings(self) -> dict:
        return self.settings.model_dump()

    def snapshot(self) -> dict:
        e = self.env
        return {
            "type": "state",
            "settings": self.public_settings(),
            "net": self.net.snapshot(),
            "pipeline": self.pipeline.snapshot(),
            "speech": self.speech.status(),
            "telemetry": self.telemetry.last,
            "plugins": self.plugins.snapshot(),
            "confirms": self.confirm.pending(),
            "brains": {
                "cloud": {"model": e.cloud_model, "configured": bool(e.cloud_api_key), "base_url": e.cloud_base_url},
                "local": {"model": e.local_model, "configured": True, "base_url": e.local_base_url},
            },
            "history": [
                {"id": t.id, "role": t.role, "text": t.content, "brain": t.brain, "private": t.private, "ts": t.ts}
                for t in self.router.history[-60:]
            ],
        }
